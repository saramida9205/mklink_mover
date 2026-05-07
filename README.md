# MkLink Mover

C드라이브의 폴더를 다른 드라이브로 이동하고 심볼릭 링크(mklink)를 생성하여 **C드라이브 용량 부족 문제를 해결**하는 Windows 유틸리티입니다.

## 주요 기능

- 📁 원본 폴더를 타겟 드라이브로 **완전 복사** (숨김 파일, 하위 폴더 포함)
- ✅ 복사 완료 후 파일 수/크기 **무결성 검증**
- 🔗 원본 삭제 후 `mklink /d` **심볼릭 링크 자동 생성**
- 🔄 오류 발생 시 **자동 원상복구**
- 🔍 파일 잠금 시 **프로세스 감지** 및 종료/재시도 옵션 제공
- 🛡️ 관리자 권한 자동 요청 (UAC)

## 사용법

1. `MkLink_Mover.exe` 실행 (관리자 권한 자동 요청)
2. **원본 폴더** 선택 (예: `C:\Program Files (x86)\HNC`)
3. **타겟 폴더** 선택 (예: `D:\C_Program Files (x86)`)
4. **실행** 버튼 클릭

### 실행 과정

```
복사 → 검증 → 원본 삭제 → 심볼릭 링크 생성
```

위 예시의 경우 아래 명령이 자동 실행됩니다:
```
mklink /d "C:\Program Files (x86)\HNC" "D:\C_Program Files (x86)\HNC"
```

## ⚠️ 주의사항

> **모든 프로그램 폴더가 이동 가능한 것은 아닙니다.**
>
> 다음과 같은 폴더는 이동하면 시스템 오류가 발생할 수 있습니다:
>
> - `C:\Windows` 및 하위 시스템 폴더
> - `C:\Program Files\Windows*` 등 Windows 핵심 구성 요소
> - 부팅 시 초기 로드되는 드라이버/서비스 폴더
> - 레지스트리에 절대 경로가 하드코딩된 일부 프로그램
>
> 이동 전에 해당 프로그램이 심볼릭 링크를 통해 정상 작동하는지 확인하시기 바랍니다.
> 중요한 폴더는 반드시 **백업 후** 진행하세요.

## 빌드 방법

```bash
pip install pyinstaller
pyinstaller --onefile --noconsole --name "MkLink_Mover" --uac-admin mklink_mover.py
```

빌드 결과: `dist/MkLink_Mover.exe`

## 요구 사항

- Windows 10 / 11
- 관리자 권한

## 라이선스

MIT License

---

© SaRaMN_ida(망고아빠)
