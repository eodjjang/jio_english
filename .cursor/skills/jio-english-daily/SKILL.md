---
name: jio-english-daily
description: >-
  Runs and maintains the jio_english Windows daily pipeline (Gemini worksheet JSON,
  YouTube or backup script, B1 polish, Edge TTS mp3, docx worksheet, optional print,
  scheduled task helpers). Use when the user mentions jio_english, 지오 영어,
  데일리 영어 학습지, run_daily, run_scheduled, Register-JioEnglishScheduledTask,
  or this repo's automation/design doc.
---

# jio_english 데일리 파이프라인

## 역할

이 저장소는 **중1~2용 데일리 영어 학습지**를 로컬에서 한 번에 만든다.

1. **Phase 1**: `data/b1_high_frequency_pool.txt`에서 10단어 무작위 추출 → Gemini가 `worksheet.json` 생성 → YouTube 스크립트(또는 백업) → B1 윤문 `script_b1.txt`
2. **Phase 2**: 대화 MP3 `_1`, 스크립트 MP3 `_2`, `학습자료.docx` 생성 후 `DESKTOP_OUTPUT_PATH`(기본: 바탕화면 `지오 영어_영빈`)로 복사. 선택적으로 `JIO_AUTO_PRINT=1`이면 docx 인쇄 요청.

상세 설계·스케줄 절차: 저장소 루트 `데일리_영어학습_자동화_설계서_V3.md` §4.

## 에이전트가 할 일

### 한 번 실행(검증·사용자 요청 시)

저장소 루트에서, 가상환경 파이썬으로 모듈 실행. **에이전트가 직접 터미널에서 실행**한다(사용자에게만 시키지 않음).

```powershell
Set-Location <repo-root>
$env:PYTHONPATH = "$PWD/src"
$env:PYTHONUTF8 = "1"
$env:JIO_NO_PAUSE = "1"
.\.venv\Scripts\python.exe -u -m jio_english run
```

- `.env`에 `GEMINI_API_KEY` 필수. `CHROME_USER_DATA_DIR` 비우면 YouTube는 백업 스크립트.
- 산출: `runs/run_YYYYMMDD_HHMMSS/` 및 바탕화면(또는 `DESKTOP_OUTPUT_PATH`)에 `날짜_1.mp3`, `날짜_2.mp3`, `날짜_학습자료.docx`.

### 스케줄(안내·수정 시)

- **권장**: `run_scheduled.bat`을 작업 스케줄러 동작으로 지정. **조건**에서 「컴퓨터를 깨워 이 작업 실행」.
- **자동 등록**: 관리자 PowerShell에서 `tools/Register-JioEnglishScheduledTask.ps1` (`-Time`, `-Unregister` 옵션은 스크립트 주석 참고).

### 코드·프롬프트 변경 시

- 워크시트 형식·검증: `src/jio_english/phase1_content.py`, `prompts/system_worksheet_json.txt`, `prompts/worksheet_user_intro.txt`
- DOCX·인쇄: `src/jio_english/phase2_rpa.py`
- TTS: `src/jio_english/phase2_tts.py`
- 단어 풀: `data/b1_high_frequency_pool.txt`

## 환경 변수 요약

| 변수 | 용도 |
|------|------|
| `GEMINI_API_KEY` | 필수 |
| `GEMINI_MODEL` | 선택 (기본 모델은 코드/예시 참고) |
| `DESKTOP_OUTPUT_PATH` | 산출 복사 폴더 |
| `CHROME_USER_DATA_DIR` | YouTube Playwright용 Chrome 프로필 |
| `JIO_WORD_SEED` | 10단어 추첨 시드(재현) |
| `JIO_AUTO_PRINT` | docx 저장 후 Windows 인쇄 동사 |
| `JIO_NO_PAUSE` | `run_daily.bat` 끝 `pause` 생략 (스케줄/`run_scheduled.bat`) |

전체 예시: `.env.example`.

## 주의

- 장시간·네트워크(Gemini, Edge TTS) 의존. 타임아웃 넉넉히.
- 인쇄·Playwright는 **로그온/잠금/Word 연결** 환경에 따라 실패할 수 있음 → 로그·`runs`·에스컬레이션 폴더 확인.
