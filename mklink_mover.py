"""
MkLink Mover - C드라이브 용량 절약 유틸리티
폴더를 다른 드라이브로 이동 후 심볼릭 링크를 생성합니다.
"""
import os
import sys
import ctypes
import shutil
import subprocess
import threading
import filecmp
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from pathlib import Path
import stat
import time
import json


def is_admin():
    try:
        return ctypes.windll.shell32.IsUserAnAdmin()
    except:
        return False


def run_as_admin():
    """관리자 권한으로 재실행"""
    ctypes.windll.shell32.ShellExecuteW(
        None, "runas", sys.executable, f'"{os.path.abspath(__file__)}"', None, 1
    )
    sys.exit()


def find_locking_processes(folder_path):
    """폴더를 사용 중인 프로세스 목록 반환 [{pid, name, path}]"""
    processes = []
    try:
        # PowerShell로 해당 폴더 경로를 사용하는 프로세스 검색
        ps_script = f'''
$folder = "{folder_path.replace(chr(92), chr(92)*2)}"
$result = @()
Get-Process | Where-Object {{ $_.Path -and $_.Path -like "$folder*" }} | ForEach-Object {{
    $result += @{{ pid=$_.Id; name=$_.ProcessName; path=$_.Path }}
}}
# Also check via handle if available
try {{
    $handles = & handle.exe -accepteula "$folder" 2>$null
    if ($handles) {{
        $handles | Select-String "pid: (\d+)" | ForEach-Object {{
            $pid = $_.Matches.Groups[1].Value
            $proc = Get-Process -Id $pid -ErrorAction SilentlyContinue
            if ($proc) {{
                $result += @{{ pid=[int]$pid; name=$proc.ProcessName; path=$proc.Path }}
            }}
        }}
    }}
}} catch {{}}
$result | ConvertTo-Json -Compress
'''
        result = subprocess.run(
            ["powershell", "-NoProfile", "-Command", ps_script],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=15
        )
        if result.stdout.strip():
            data = json.loads(result.stdout.strip())
            if isinstance(data, dict):
                data = [data]
            # 중복 제거
            seen = set()
            for p in data:
                pid = p.get("pid")
                if pid and pid not in seen:
                    seen.add(pid)
                    processes.append(p)
    except Exception:
        pass

    if not processes:
        # 대안: wmic로 검색
        try:
            norm = folder_path.replace("\\", "\\\\").lower()
            result = subprocess.run(
                ["wmic", "process", "where",
                 f"ExecutablePath like '%{norm}%'",
                 "get", "ProcessId,Name,ExecutablePath", "/format:csv"],
                capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=10
            )
            for line in result.stdout.strip().split("\n"):
                parts = line.strip().split(",")
                if len(parts) >= 4 and parts[1]:
                    try:
                        processes.append({
                            "pid": int(parts[3]),
                            "name": parts[2],
                            "path": parts[1]
                        })
                    except ValueError:
                        pass
        except Exception:
            pass

    return processes


class MkLinkMover:
    def __init__(self, root):
        self.root = root
        self.root.title("MkLink Mover - C드라이브 용량 절약")
        self.root.geometry("750x620")
        self.root.resizable(False, False)
        self.root.configure(bg="#1a1a2e")
        self.running = False

        self._setup_styles()
        self._build_ui()

    def _setup_styles(self):
        style = ttk.Style()
        style.theme_use("clam")
        bg = "#1a1a2e"
        fg = "#e0e0e0"
        accent = "#0f3460"
        btn_bg = "#e94560"

        style.configure("TFrame", background=bg)
        style.configure("TLabel", background=bg, foreground=fg, font=("Segoe UI", 10))
        style.configure("Title.TLabel", background=bg, foreground="#e94560", font=("Segoe UI", 16, "bold"))
        style.configure("Sub.TLabel", background=bg, foreground="#a0a0b0", font=("Segoe UI", 9))
        style.configure("TButton", background=btn_bg, foreground="white", font=("Segoe UI", 10, "bold"), padding=8)
        style.map("TButton", background=[("active", "#c23050")])
        style.configure("Run.TButton", background="#16c784", foreground="white", font=("Segoe UI", 12, "bold"), padding=12)
        style.map("Run.TButton", background=[("active", "#12a06a")])
        style.configure("TEntry", fieldbackground="#16213e", foreground=fg, font=("Segoe UI", 10))
        style.configure("Green.Horizontal.TProgressbar", troughcolor="#16213e", background="#16c784")

    def _build_ui(self):
        main = ttk.Frame(self.root, padding=20)
        main.pack(fill="both", expand=True)

        # 제목
        ttk.Label(main, text="📁 MkLink Mover", style="Title.TLabel").pack(pady=(0, 5))
        ttk.Label(main, text="폴더를 다른 드라이브로 이동하고 심볼릭 링크를 생성합니다", style="Sub.TLabel").pack(pady=(0, 15))

        # 원본 폴더
        f1 = ttk.Frame(main)
        f1.pack(fill="x", pady=5)
        ttk.Label(f1, text="원본 폴더 (이동할 폴더):").pack(anchor="w")
        row1 = ttk.Frame(f1)
        row1.pack(fill="x", pady=3)
        self.src_var = tk.StringVar()
        self.src_entry = ttk.Entry(row1, textvariable=self.src_var)
        self.src_entry.pack(side="left", fill="x", expand=True, padx=(0, 5))
        ttk.Button(row1, text="찾아보기", command=self._browse_src).pack(side="right")

        # 타겟 폴더
        f2 = ttk.Frame(main)
        f2.pack(fill="x", pady=5)
        ttk.Label(f2, text="타겟 폴더 (이동 목적지):").pack(anchor="w")
        row2 = ttk.Frame(f2)
        row2.pack(fill="x", pady=3)
        self.dst_var = tk.StringVar()
        self.dst_entry = ttk.Entry(row2, textvariable=self.dst_var)
        self.dst_entry.pack(side="left", fill="x", expand=True, padx=(0, 5))
        ttk.Button(row2, text="찾아보기", command=self._browse_dst).pack(side="right")

        # 미리보기
        prev = ttk.Frame(main)
        prev.pack(fill="x", pady=10)
        ttk.Label(prev, text="▶ 실행 미리보기:", style="Sub.TLabel").pack(anchor="w")
        self.preview_var = tk.StringVar(value="원본과 타겟 폴더를 선택하세요")
        self.preview_label = ttk.Label(prev, textvariable=self.preview_var, wraplength=700, foreground="#7ec8e3")
        self.preview_label.pack(anchor="w", pady=3)

        # 실행 버튼
        self.run_btn = ttk.Button(main, text="▶  실행", style="Run.TButton", command=self._start)
        self.run_btn.pack(pady=10)

        # 진행바
        self.progress = ttk.Progressbar(main, style="Green.Horizontal.TProgressbar", mode="determinate", length=700)
        self.progress.pack(fill="x", pady=5)
        self.progress_label = ttk.Label(main, text="대기 중", style="Sub.TLabel")
        self.progress_label.pack()

        # 로그
        log_frame = ttk.Frame(main)
        log_frame.pack(fill="both", expand=True, pady=5)
        ttk.Label(log_frame, text="작업 로그:").pack(anchor="w")
        self.log_text = tk.Text(log_frame, height=12, bg="#16213e", fg="#e0e0e0", font=("Consolas", 9),
                                insertbackground="white", relief="flat", bd=0)
        self.log_text.pack(fill="both", expand=True, pady=3)
        scrollbar = ttk.Scrollbar(self.log_text, command=self.log_text.yview)
        scrollbar.pack(side="right", fill="y")
        self.log_text.configure(yscrollcommand=scrollbar.set)

        # 카피라이터
        ttk.Label(main, text="© SaRaMN_ida(망고아빠)", style="Sub.TLabel").pack(anchor="e", pady=(5, 0))

        # 이벤트 바인딩
        self.src_var.trace_add("write", lambda *a: self._update_preview())
        self.dst_var.trace_add("write", lambda *a: self._update_preview())

    def _browse_src(self):
        d = filedialog.askdirectory(title="원본 폴더 선택")
        if d:
            self.src_var.set(d.replace("/", "\\"))

    def _browse_dst(self):
        d = filedialog.askdirectory(title="타겟 폴더 선택")
        if d:
            self.dst_var.set(d.replace("/", "\\"))

    def _update_preview(self):
        src = self.src_var.get().strip()
        dst = self.dst_var.get().strip()
        if src and dst:
            folder_name = os.path.basename(src)
            final_dst = os.path.join(dst, folder_name)
            self.preview_var.set(
                f"복사: {src} → {final_dst}\n"
                f"링크: mklink /d \"{src}\" \"{final_dst}\""
            )
        else:
            self.preview_var.set("원본과 타겟 폴더를 선택하세요")

    def log(self, msg):
        self.root.after(0, self._log_safe, msg)

    def _log_safe(self, msg):
        self.log_text.insert("end", msg + "\n")
        self.log_text.see("end")

    def set_progress(self, value, text=""):
        self.root.after(0, self._progress_safe, value, text)

    def _progress_safe(self, value, text):
        self.progress["value"] = value
        if text:
            self.progress_label.config(text=text)

    def _ask_user_on_main_thread(self, title, message, choices):
        """워커 스레드에서 메인 스레드로 사용자 입력 요청. choices 예: ['retry','kill','cancel']"""
        result = {"value": None}
        event = threading.Event()

        def ask():
            dlg = tk.Toplevel(self.root)
            dlg.title(title)
            dlg.configure(bg="#1a1a2e")
            dlg.resizable(False, False)
            dlg.grab_set()
            dlg.attributes("-topmost", True)

            # 메시지
            tk.Label(dlg, text=message, bg="#1a1a2e", fg="#e0e0e0",
                     font=("Segoe UI", 10), justify="left", wraplength=500,
                     padx=20, pady=15).pack()

            btn_frame = tk.Frame(dlg, bg="#1a1a2e")
            btn_frame.pack(pady=10)

            button_config = {
                "retry": ("🔄 재시도", "#f0ad4e"),
                "kill": ("⚠️ 프로세스 종료 후 재시도", "#e94560"),
                "cancel": ("❌ 취소 (원상복구)", "#6c757d"),
            }
            for choice in choices:
                text, color = button_config.get(choice, (choice, "#0f3460"))
                btn = tk.Button(btn_frame, text=text, bg=color, fg="white",
                                font=("Segoe UI", 10, "bold"), padx=15, pady=5,
                                relief="flat", cursor="hand2",
                                command=lambda c=choice: [result.update({"value": c}), event.set(), dlg.destroy()])
                btn.pack(side="left", padx=5)

            dlg.protocol("WM_DELETE_WINDOW", lambda: [result.update({"value": "cancel"}), event.set(), dlg.destroy()])
            # 화면 중앙 배치
            dlg.update_idletasks()
            x = self.root.winfo_x() + (self.root.winfo_width() - dlg.winfo_width()) // 2
            y = self.root.winfo_y() + (self.root.winfo_height() - dlg.winfo_height()) // 2
            dlg.geometry(f"+{x}+{y}")

        self.root.after(0, ask)
        event.wait()
        return result["value"]

    def _kill_processes(self, processes):
        """프로세스 목록의 프로세스를 강제 종료"""
        killed = []
        for p in processes:
            pid = p.get("pid")
            name = p.get("name", "unknown")
            try:
                subprocess.run(["taskkill", "/F", "/PID", str(pid)],
                               capture_output=True, timeout=10)
                killed.append(f"{name} (PID:{pid})")
                self.log(f"  프로세스 종료: {name} (PID:{pid})")
            except Exception as e:
                self.log(f"  프로세스 종료 실패: {name} (PID:{pid}) - {e}")
        time.sleep(1)  # 프로세스 종료 대기
        return killed

    def _start(self):
        if self.running:
            return
        src = self.src_var.get().strip()
        dst = self.dst_var.get().strip()

        if not src or not dst:
            messagebox.showwarning("경고", "원본 폴더와 타겟 폴더를 모두 선택하세요.")
            return
        if not os.path.isdir(src):
            messagebox.showerror("오류", f"원본 폴더가 존재하지 않습니다:\n{src}")
            return
        if os.path.islink(src) or os.path.isdir(src) and os.path.islink(src):
            # junction 체크
            try:
                result = subprocess.run(["fsutil", "reparsepoint", "query", src],
                                        capture_output=True, text=True)
                if result.returncode == 0:
                    messagebox.showwarning("경고", "원본 폴더가 이미 심볼릭 링크/정션입니다.")
                    return
            except:
                pass

        folder_name = os.path.basename(src)
        final_dst = os.path.join(dst, folder_name)
        if os.path.exists(final_dst):
            messagebox.showerror("오류", f"타겟 경로에 이미 폴더가 존재합니다:\n{final_dst}")
            return

        # 동일 드라이브 체크
        src_drive = os.path.splitdrive(src)[0].upper()
        dst_drive = os.path.splitdrive(dst)[0].upper()
        if src_drive == dst_drive:
            if not messagebox.askyesno("확인", "원본과 타겟이 같은 드라이브입니다.\n용량 절약 효과가 없습니다. 계속하시겠습니까?"):
                return

        confirm = messagebox.askyesno(
            "확인",
            f"다음 작업을 실행합니다:\n\n"
            f"1. 복사: {src}\n   → {final_dst}\n"
            f"2. 원본 삭제 후 심볼릭 링크 생성\n\n"
            f"계속하시겠습니까?"
        )
        if not confirm:
            return

        self.running = True
        self.run_btn.config(state="disabled")
        self.log_text.delete("1.0", "end")
        threading.Thread(target=self._execute, args=(src, dst, final_dst), daemon=True).start()

    def _execute(self, src, dst, final_dst):
        stage = 0  # 0=시작전, 1=복사완료, 2=검증완료, 3=원본삭제완료, 4=링크생성완료

        def remove_readonly(func, path, excinfo):
            os.chmod(path, stat.S_IWRITE)
            func(path)

        def rollback():
            """stage에 따라 원상복구 수행"""
            self.log(f"\n🔄 원상복구 시작 (stage={stage})...")
            try:
                if stage < 3:
                    # 원본이 아직 존재 → 타겟만 삭제하면 됨
                    if os.path.isdir(final_dst):
                        self.log(f"  타겟 폴더 삭제 중: {final_dst}")
                        shutil.rmtree(final_dst, onerror=remove_readonly)
                        self.log(f"  ✅ 타겟 폴더 삭제 완료")
                    self.log(f"  ✅ 원상복구 완료 (원본 유지됨)")
                elif stage == 3:
                    # 원본 삭제됨, 링크 아직 없음 → 타겟을 원본 위치로 복원
                    self.log(f"  타겟을 원본 위치로 복원 중...")
                    # robocopy로 복원 (shutil.move는 크로스드라이브 시 느림)
                    cmd = [
                        "robocopy", final_dst, src,
                        "/E", "/MOVE", "/COPY:DAT", "/DCOPY:DAT",
                        "/R:3", "/W:1", "/NP", "/NFL", "/NDL", "/MT:8",
                    ]
                    proc = subprocess.run(cmd, capture_output=True, text=True,
                                          encoding="utf-8", errors="replace")
                    if proc.returncode >= 8:
                        # robocopy 실패 시 shutil로 재시도
                        self.log(f"  robocopy 복원 실패, shutil로 재시도...")
                        if os.path.isdir(final_dst):
                            shutil.copytree(final_dst, src, dirs_exist_ok=True)
                            shutil.rmtree(final_dst, onerror=remove_readonly)
                    # 남은 타겟 폴더 정리
                    if os.path.isdir(final_dst):
                        shutil.rmtree(final_dst, onerror=remove_readonly)
                    if os.path.isdir(src):
                        self.log(f"  ✅ 원상복구 완료 (원본 복원됨)")
                    else:
                        self.log(f"  ❌ 원상복구 실패: 원본 복원 불가")
            except Exception as re:
                self.log(f"  ❌ 원상복구 중 오류: {re}")
                self.log(f"  ⚠️ 수동 복구 필요!")
                self.log(f"     원본: {src}")
                self.log(f"     타겟: {final_dst}")

        try:
            # Step 1: 복사
            self.set_progress(0, "파일 복사 준비 중...")
            self.log(f"[1/4] 폴더 복사 시작: {src} → {final_dst}")

            total_files = sum(1 for _ in Path(src).rglob("*"))
            self.log(f"  총 {total_files}개 항목 발견")

            self.set_progress(10, "robocopy로 복사 중...")
            cmd = [
                "robocopy", src, final_dst,
                "/E", "/COPY:DAT", "/DCOPY:DAT",
                "/R:3", "/W:1", "/NP", "/NFL", "/NDL", "/MT:8",
            ]
            proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
            if proc.returncode >= 8:
                self.log(f"  ❌ robocopy 오류 (코드: {proc.returncode})")
                self.log(proc.stdout[-500:] if proc.stdout else "")
                self.log(proc.stderr[-500:] if proc.stderr else "")
                raise Exception(f"robocopy 실패 (코드: {proc.returncode})")

            stage = 1
            self.log(f"  ✅ 복사 완료")
            self.set_progress(50, "복사 검증 중...")

            # Step 2: 검증
            self.log(f"[2/4] 복사 검증 시작...")
            src_items = set()
            src_sizes = {}
            for p in Path(src).rglob("*"):
                rel = p.relative_to(src)
                src_items.add(str(rel))
                if p.is_file():
                    src_sizes[str(rel)] = p.stat().st_size

            dst_items = set()
            dst_sizes = {}
            for p in Path(final_dst).rglob("*"):
                rel = p.relative_to(final_dst)
                dst_items.add(str(rel))
                if p.is_file():
                    dst_sizes[str(rel)] = p.stat().st_size

            missing = src_items - dst_items
            if missing:
                self.log(f"  ❌ 누락된 항목 {len(missing)}개:")
                for m in list(missing)[:10]:
                    self.log(f"    - {m}")
                raise Exception(f"검증 실패: {len(missing)}개 항목 누락")

            size_mismatch = []
            for rel, size in src_sizes.items():
                if rel in dst_sizes and dst_sizes[rel] != size:
                    size_mismatch.append(rel)
            if size_mismatch:
                self.log(f"  ❌ 크기 불일치 {len(size_mismatch)}개")
                raise Exception(f"검증 실패: {len(size_mismatch)}개 파일 크기 불일치")

            stage = 2
            self.log(f"  ✅ 검증 완료 ({len(src_items)}개 항목, 모두 일치)")
            self.set_progress(70, "원본 폴더 삭제 중...")

            # Step 3: 원본 삭제 (프로세스 잠금 감지 포함)
            self.log(f"[3/4] 원본 폴더 삭제 중: {src}")
            max_retries = 5
            for attempt in range(max_retries):
                try:
                    shutil.rmtree(src, onerror=remove_readonly)
                    stage = 3
                    break
                except PermissionError as pe:
                    self.log(f"  ⚠️ 삭제 실패 (시도 {attempt+1}/{max_retries}): 파일이 사용 중")
                    self.log(f"    {pe}")

                    # 잠금 프로세스 탐지
                    self.log(f"  🔍 폴더를 사용 중인 프로세스 검색 중...")
                    locking = find_locking_processes(src)

                    if locking:
                        proc_list = "\n".join([f"  • {p['name']} (PID:{p['pid']})" for p in locking])
                        self.log(f"  발견된 프로세스:")
                        for p in locking:
                            self.log(f"    - {p['name']} (PID:{p['pid']}) {p.get('path','')}")

                        msg = (f"다음 프로세스가 폴더를 사용 중입니다:\n\n"
                               f"{proc_list}\n\n"
                               f"어떻게 하시겠습니까?")
                        choice = self._ask_user_on_main_thread(
                            "프로세스 잠금 감지", msg, ["kill", "retry", "cancel"])
                    else:
                        self.log(f"  프로세스를 특정할 수 없습니다.")
                        msg = (f"파일이 다른 프로그램에 의해 사용 중입니다.\n\n"
                               f"오류: {pe}\n\n"
                               f"해당 프로그램을 직접 종료한 후 재시도하세요.")
                        choice = self._ask_user_on_main_thread(
                            "파일 사용 중", msg, ["retry", "cancel"])

                    if choice == "kill":
                        self._kill_processes(locking)
                        self.log(f"  프로세스 종료 완료, 재시도...")
                        continue
                    elif choice == "retry":
                        self.log(f"  사용자 재시도 요청...")
                        continue
                    else:  # cancel
                        raise Exception("사용자가 작업을 취소했습니다 (프로세스 잠금)")
                except OSError as oe:
                    self.log(f"  ⚠️ 삭제 실패: {oe}")
                    msg = (f"폴더 삭제 중 오류가 발생했습니다:\n\n{oe}\n\n"
                           f"해당 파일을 사용하는 프로그램을 종료한 후 재시도하세요.")
                    choice = self._ask_user_on_main_thread(
                        "삭제 오류", msg, ["retry", "cancel"])
                    if choice == "retry":
                        continue
                    else:
                        raise Exception(f"사용자가 작업을 취소했습니다: {oe}")
            else:
                raise Exception(f"원본 폴더 삭제 실패: {max_retries}회 시도 초과")
            self.log(f"  ✅ 원본 삭제 완료")
            self.set_progress(85, "심볼릭 링크 생성 중...")

            # Step 4: mklink 생성
            self.log(f"[4/4] 심볼릭 링크 생성...")
            self.log(f'  mklink /d "{src}" "{final_dst}"')
            result = subprocess.run(
                ["cmd", "/c", "mklink", "/d", src, final_dst],
                capture_output=True, text=True, encoding="utf-8", errors="replace"
            )
            if result.returncode != 0:
                self.log(f"  ❌ mklink 실패: {result.stderr}")
                raise Exception("mklink 생성 실패")

            stage = 4
            self.log(f"  ✅ 심볼릭 링크 생성 완료")

            # 결과 확인
            if os.path.isdir(src):
                self.log(f"\n✅ 모든 작업 완료!")
                self.log(f"  원본 위치: {src} (심볼릭 링크)")
                self.log(f"  실제 위치: {final_dst}")

                total_size = sum(f.stat().st_size for f in Path(final_dst).rglob("*") if f.is_file())
                size_mb = total_size / (1024 * 1024)
                size_gb = total_size / (1024 * 1024 * 1024)
                if size_gb >= 1:
                    self.log(f"  절약된 용량: {size_gb:.2f} GB")
                else:
                    self.log(f"  절약된 용량: {size_mb:.1f} MB")
            else:
                raise Exception("링크 확인 실패")

            self.set_progress(100, "✅ 완료!")
            self.root.after(0, lambda: messagebox.showinfo("완료", "폴더 이동 및 심볼릭 링크 생성이 완료되었습니다!"))

        except Exception as e:
            self.log(f"\n❌ 오류 발생: {e}")
            if stage < 4:
                rollback()
            self.set_progress(0, "❌ 오류 발생 (원상복구됨)")
            self.root.after(0, lambda: messagebox.showerror("오류", f"{e}\n\n원상복구가 수행되었습니다."))
        finally:
            self.running = False
            self.root.after(0, lambda: self.run_btn.config(state="normal"))


def main():
    if not is_admin():
        resp = messagebox.askyesno(
            "관리자 권한 필요",
            "이 프로그램은 심볼릭 링크 생성을 위해\n관리자 권한이 필요합니다.\n\n관리자 권한으로 재실행하시겠습니까?"
        )
        if resp:
            run_as_admin()
        else:
            sys.exit()

    root = tk.Tk()
    app = MkLinkMover(root)
    root.mainloop()


if __name__ == "__main__":
    main()
