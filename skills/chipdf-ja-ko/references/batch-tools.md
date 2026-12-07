# 필요한 번역 데이터와 문제만 읽기

`scripts/batch_tools.py`는 표준 라이브러리만 사용하며 설치본과 함께 배포된다. 번역·시각 검수는 에이전트가 하고, 이 도구는 긴 ID·해시 복사와 반복 형식 검사만 담당한다. `<helper>`는 이 스크립트의 절대 경로다.

## 작은 번역 묶음

`python <helper> pack <sources.json> --pages 1-3 --limit 40 --output <new-batch-dir>`

출력에는 `n`(짧은 번호), 페이지, 원문과 필요한 화자·문맥만 나온다. 원래 ID·해시·좌표·crop은 `batch.json`에 보관하고 같은 축약 입력을 `view.json`에 저장한다. 원문은 요약하거나 자르지 않는다. `context.json`에는 용어집·확정 번역을 보관하므로 관련 부분을 최초 한 번 확인한다. 거대한 `sources.json`·`batch.json`·문맥 파일 전체를 반복 출력하지 않는다.

- 기본은 미번역 항목이며 `--offset 40`으로 같은 스냅샷의 다음 묶음을 읽는다. 기존 번역을 참조·수정해야 할 때만 `--include-translated`를 쓴다. 빈 페이지를 지정하면 자동 통과하지 않고 원본을 확인하도록 오류를 낸다.
- 문장·대화가 묶음 또는 페이지 경계를 넘으면 앞뒤의 관련 원문과 화자·문맥을 확인하고 이어서 번역한다. 같은 문구도 문맥이 다르면 합치지 않는다.
- 좌표·crop이 필요한 항목만 `python <helper> detail <batch-dir> --n 1`로 읽는다. 모델에 보이지 않은 메타데이터를 추측하지 않는다.

번역은 다음처럼 짧은 번호로 `<answers.json>`에 작성한다. 기본 역할은 `body`이며 가로쓰기 `body`·`dialogue`·`description`은 왼쪽 정렬만 허용한다. 제목·이름표·버튼은 역할과 정렬을 명시한다. 세로쓰기는 `writing_mode: "vertical-rl"`을 명시한다.

```json
{"entries":[
  {"n":1,"target":"「기다려！」","role":"dialogue"},
  {"n":2,"target":"등장인물","role":"title","layout":{"align":"center"}}
]}
```

`python <helper> merge <batch-dir> <answers.json> --defaults <layout-defaults.json> --output <translations.json>`

`--defaults`는 선택 사항이다. 공통 `font_family`·`font_size`·정렬 등 지원되는 layout 객체를 파일로 한 번 정하면 항목마다 반복 작성하지 않는다. 항목별 `layout`은 공통값을 덮어쓴다. 위치는 필요한 항목에만 지정한다. 출력에는 원래 프로젝트 ID·항목 ID·원문 해시가 복원되며 기존 `apply --no-fit`으로 적용할 수 있다. 부분 답변은 해당 항목만 출력하고 남은 개수를 알린다. 기존 파일은 덮어쓰지 않는다.

- 원문 스냅샷 변경·ID 중복·없는 번호·빈 번역·지원하지 않는 서식은 거절한다. source가 바뀌었으면 새로 pack한다.
- 원문 따옴표·괄호·말줄임표·대시 등이 달라지면 기본적으로 멈춘다. OCR 오독은 원본 이미지 확인 후 `corrected_source`로 바로잡되 원래 해시는 유지한다. 대조표 문구를 복사했어도 기호를 원본에 맞춘다.
- 여러 상자에 걸친 인용부호를 옮기는 등 원본과 실제 대조하여 의도한 변경임을 확인한 경우에만 `--reviewed-symbol-changes`를 사용한다. 단순히 검사를 통과시키려고 쓰지 않는다. 변경한 번호는 출력 요약에 남는다.
- 자동 검사는 의미·화자·시각적 정렬·완역을 증명하지 않는다. 결과의 왼쪽 시작점과 모든 원문 기호는 최종 파일에서도 확인한다.

## 출력 결과 요약

런처의 export 결과나 `report.json`을 UTF-8 파일로 보관한 뒤 `python <helper> summary <result.json> --limit 10`으로 읽는다. 예를 들어 셸에서 런처 stdout을 결과 파일로 리다이렉트하고 요약 명령을 실행한다. Windows PowerShell 5에서는 UTF-8로 저장되었는지 확인한다.

요약에는 출력 경로·용량·이미지 대체 페이지·자동 문제 개수와 처음 10개 위치만 나온다. `issues_omitted`가 있으면 원본 보고서에서 나머지 문제도 처리한다. 경고가 없는 단순 통과 결과는 다시 전체 출력하지 않는다. `needs_review`는 주의 신호이며 `false`여도 시각 검수 완료를 뜻하지 않는다. 이미지 페이지가 원본 이미지 자료인지, 불필요한 래스터화인지 판단하는 책임은 에이전트에게 있다.
