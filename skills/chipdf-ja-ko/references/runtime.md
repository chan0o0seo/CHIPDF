# 실행 환경

코코포리아(CCFOLIA) 룸 ZIP 번역 요청에는 [ccfolia-room.md](ccfolia-room.md)를 먼저 읽는다. JSON 문구와 이미지 속 글자를 함께 번역하고 명령·장면·자산 참조를 보존하여 가져오기용 ZIP을 만든다. `scripts/ccfolia_room.py`는 설치본 연결 없이 ZIP 조사·번역표 초안(`inspect --template`)·한국어 룸 ZIP 재구성(`build`)·파일 검사(`validate`)를 수행하며, ChiPDF는 이미지 문구 작업에 사용한다. 아래 PDF 흐름을 룸 ZIP에 그대로 실행하지 않는다.

이 스킬의 `scripts/chipdf_agent.py`는 설치된 ChiPDF 실행 파일을 찾아 호출하는 런처다. 런처는 Python 표준 라이브러리만 사용한다. `python`이 PATH에 없으면 workspace dependency 도구로 Codex가 제공하는 Python을 찾는다. PDF·OCR·Qt 의존성과 모델은 자동화 기능이 포함된 ChiPDF 배포본 내부 것을 사용하므로 소스 폴더나 `.deps`를 연결할 필요가 없다.

먼저 `python <script> info`로 설치와 자동화 지원 여부를 확인한다. 실행 파일 이름이나 설치 경로를 추측해 먼저 직접 호출하지 않는다. Windows 설치 레지스트리, 설치 시 스킬 옆에 생성한 `chipdf-install.ini`, 기본 설치 폴더, PATH, 기억한 이동식 경로, 현재 작업 폴더와 스킬 주변의 실행 파일/`latest-build.json`을 탐색한다. Windows 샌드박스가 `LOCALAPPDATA`를 임시 위치로 바꾼 경우 실제 `USERPROFILE/AppData/Local`의 연결 설정과 기본 설치 폴더도 확인한다. macOS는 Applications의 ChiPDF.app도 탐색한다. 응답의 `protocol`이 `chipdf-ja-ko/1`인지 확인한다. 현재 구버전 실행 파일은 자동화 명령을 지원하지 않을 수 있으며, 이때는 자동화 지원 배포본으로 업데이트해야 한다. 정상 연결 전에는 번역 작업을 시작하지 않는다.

이동식 버전이나 찾지 못한 설치는 `python <script> --exe <ChiPDF-executable-or-app> --remember info`로 한 번 지정한다. 자동 탐색으로 이동식 배포본을 찾았다면 `python <script> --remember info`로 검증된 경로를 저장하여 다른 작업 폴더에서도 이어 쓴다. 검증된 경로는 사용자 설정에 저장되어 이후 자동으로 찾는다. `CHIPDF_EXE` 환경변수로도 경로를 지정할 수 있다. 런처의 실제 오류를 확인한 뒤 설치 누락, 자동화 미지원, 권한/실행 오류를 구분한다. 경로 탐색 실패만으로 앱 고장이나 자동화 미지원이라고 판단하지 않는다. 다른 사람에게 배포할 때는 `SKILL.md`, `scripts`, `references`를 함께 전달하고 개인 연결 설정(`chipdf-install.ini`, `agent-connection.json`)과 캐시는 포함하지 않는다.

인식·적용·미리보기·출력 명령은 Qt offscreen으로 동작하며 편집기 창을 열지 않는다. `edit` 명령은 일반 ChiPDF 편집기 창을 열어 수동 마무리로 이어간다. Windows에서는 offscreen 렌더링에 맑은 고딕과 MS Gothic을 명시적으로 로드하고 글꼴 힌팅을 끈다. 다른 글꼴은 명령 앞에 `--font-file <font.ttf>`를 지정하고 JSON의 `font_family`에 이름을 지정한다. 개발자만 필요에 따라 `--chipdf-root <source-root>`로 소스 실행을 선택할 수 있다. 아래 `<script>`는 이 스킬 런처의 절대 경로이며 셸에 맞게 인용한다.
