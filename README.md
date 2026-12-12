# listen_practice

**아는 단어를 실제로 알아듣게 만드는, 활용형 중심 일본어 청해 트레이닝 서비스**

行く는 알아도 `行っとく`, `行かされる`, `行かなきゃ`가 문장 중간에 지나가면 놓친다.
이 프로젝트는 동사의 **활용형을 문장 속에서 듣고 → 식별하고 → 받아쓰는** 연습을 제공한다.

**▶ 데모: https://kimmygraphy.github.io/listen_practice/**

## 문제

- 학습 자료는 단어를 **사전형(lemma)** 으로 가르치지만, 청해에서는 **활용·축약된 형태**가 문맥 속에서 들린다.
- 동사 수 × 활용형 수만큼 조합이 많아서, 각 형태를 실제 음성으로 들어볼 기회가 거의 없다.
- 기존 앱은 고정된 예문만 들려주고, 들은 것을 확인하는 훈련(퀴즈·받아쓰기)이 없다.

## 기능 (MVP)

| 모드 | 하는 일 |
| --- | --- |
| 단어 모드 | 활용형별 발음 듣기, 레벨·형태를 골라 랜덤 문장 듣기 |
| 퀴즈 모드 | 문장을 듣고 어떤 활용형이었는지 보기에서 고르기 |
| 받아쓰기 모드 | 문장을 듣고 목표 형태를 빈칸에 입력하기 |

- 범위: 동사 100개(N5 50 + N3 50) × 활용형 21개
- 레벨: N5, N3

## 구조

```
listen_practice/
├── engine/          # Python: 활용 엔진, 동사 목록, 테스트
├── data/            # 생성된 데이터 (conjugations.json)
├── web/             # 웹 프론트엔드 + 음성 파일 (GitHub Pages 배포)
└── .github/workflows/test.yml   # push마다 테스트 자동 실행
```

## 실행

```bash
pip install -r requirements.txt
python engine/conjugator.py   # data/conjugations.json 생성
pytest                        # 테스트
```

## 설계 결정

- **활용은 규칙 엔진, 문장은 LLM**: 활용형은 정답이 정해져 있어 코드로 만든다. LLM은 주어진 활용형으로 문장만 만든다.
- **문장 사전 생성**: 실시간 생성 대신 미리 만든 뒤 형태소 분석기(Sudachi)로 검증한 문장만 쓴다. 덕분에 서버 없이 정적 호스팅이 가능하다.
- **TTS는 Google Cloud TTS**: Google과 Azure를 비교 청취했다. Google이 톤과 자연스러움에서 앞섰다. 한자 오독(明日→あす)은 가나 읽기를 넣어 해결했다.

## 진행 상황

- [x] Phase 0 — TTS 비교 테스트, Google 선정
- [x] Phase 1a — 활용 엔진 (2,100개 활용형, 테스트 39개 통과)
- [x] Phase 1b — 활용형 음성 생성 (Google Cloud TTS, GitHub Actions)
- [x] Phase 1c — 단어 모드 웹 화면
- [x] Phase 2 — 문장 풀 파이프라인: Claude Sonnet으로 7,422문장 생성 (자동 검증 통과율 96%, 약 10달러) → Google TTS 음성화
- [x] Phase 3 — 단어 모드에 예문 듣기 + 퀴즈 모드
- [x] Phase 4 — 받아쓰기 모드 (빈칸형, 가나 정규화 채점, 글자 단위 비교)
- [x] Phase 5 — 형용사 60개 추가 (Batch API로 비용 절반)
- [x] Phase 6 — 문형 18개 추가 (문형마다 30문장)
