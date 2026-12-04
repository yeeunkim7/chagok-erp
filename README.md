# 차곡

청구서와 입금 내역을 넣으면, 어느 청구가 얼마 수금됐고 미수금이 얼마 남았는지 보여 주는 서버입니다.

Java 21 · Spring Boot · PostgreSQL

<img src="docs/screenshots/demo-matching.gif" width="300" alt="후보 찾기, 둘째 줄을 20만원으로 고쳐 확정, 미수 잔액 30만원으로 감소" />

<!-- 시연 영상 링크 자리 -->

<p>
  <img src="docs/screenshots/mobile-matching-candidates.png" width="300" alt="입금과 청구 연결 후보 조회" />
  <img src="docs/screenshots/mobile-matching-partial-confirm.png" width="300" alt="부분 입금 배분 확정 결과" />
</p>

## 왜 만들었나

회계·정산 실무에서 원장을 대조하다 중복 업로드 문제를 겪었습니다.
입금 합계가 맞아도 어느 청구가 결제됐는지는 따로 확인해야 했습니다.
같은 파일이나 요청을 다시 보내면 입금이 두 번 들어갈 수 있습니다.
정정하면서 덮어쓰면 원래 근거도 사라집니다.

## 무엇을 넣고 무엇이 나오나

넣는 것:

- 거래처
- 청구: 어느 거래처에 얼마를 청구했는지
- 입금: 언제 얼마가 들어왔는지. 직접 입력하거나 은행 CSV로 가져옵니다.

나오는 것:

- 청구별 수금 상태: 얼마가 배분됐고 얼마가 남았는지
- 미수금: 전체 미수·연체 합계, 아직 어느 청구에도 붙지 않은 입금액
- 거래처별 미결·연체 명세

## 핵심 흐름

모든 경로는 `/api/v1/tenants/{tenantId}` 아래에 있고, 로그인 세션과 사업체 권한이 필요합니다.

| 단계 | 하는 일 | API |
| --- | --- | --- |
| 1. 거래처 등록 | 청구할 상대를 만든다 | `POST /counterparties` |
| 2. 청구 등록 | 거래처에 청구 금액을 기록한다 | `POST /invoices` |
| 3. 입금 등록 | 들어온 돈을 기록한다 | `POST /payments` |
| 4. 후보 조회 | 입금과 맞을 만한 청구를 찾는다. 잔액은 바뀌지 않는다 | `POST /matching-runs` |
| 5. 배분 확정 | 사람이 고른 청구에 입금을 나눠 붙인다 | `POST /allocations` |
| 6. 배분 취소 | 확정한 묶음을 되돌린다. 원본은 남는다 | `POST /allocations/{id}/cancel` |
| 7. 미수금 요약 | 현재 미수·연체·미배분 합계를 본다 | `GET /receivables/summary?asOf=YYYY-MM-DD` |

거래처별 명세는 `GET /receivables/ledger`로 봅니다. 요청·응답 형식은 [등록](docs/RECEIVABLES_REGISTRATION.md) · [후보](docs/RECEIVABLES_MATCHING.md) · [배분](docs/RECEIVABLES_ALLOCATION.md) · [명세](docs/RECEIVABLES_LEDGER_QUERY.md) 문서에 있습니다.

## 지키는 규칙

| 규칙 | 이게 없으면 | 코드 / 테스트 |
| --- | --- | --- |
| 후보는 제안일 뿐이고, 확정은 항상 사람이 합니다 | 금액만 맞는 엉뚱한 청구에 입금이 붙어 수금 처리됩니다 | [MatchingService](backend-java/src/main/java/com/smallbiz/reconciliation/receivables/matching/MatchingService.java) / [MatchingIntegrationTest](backend-java/src/test/java/com/smallbiz/reconciliation/receivables/matching/MatchingIntegrationTest.java) |
| 같은 입금을 동시에 두 번 배분하지 못합니다. 입금·청구 행을 잠근 뒤 잔액을 다시 계산합니다 | 두 요청이 동시에 들어오면 입금액보다 많이 수금 처리됩니다 | [AllocationService](backend-java/src/main/java/com/smallbiz/reconciliation/receivables/allocation/AllocationService.java) / [AllocationIntegrationTest](backend-java/src/test/java/com/smallbiz/reconciliation/receivables/allocation/AllocationIntegrationTest.java) |
| 취소해도 원본을 남깁니다. 배분 취소와 청구 취소는 사실을 덧붙이는 방식입니다 | 정정 뒤에 왜 잔액이 바뀌었는지 설명할 근거가 사라집니다 | [InvoiceCancellationService](backend-java/src/main/java/com/smallbiz/reconciliation/receivables/InvoiceCancellationService.java) / [InvoiceCancellationIntegrationTest](backend-java/src/test/java/com/smallbiz/reconciliation/receivables/InvoiceCancellationIntegrationTest.java) |
| 같은 요청이 두 번 와도 한 번만 등록합니다 | 응답을 못 받아 다시 보낸 입금이 두 번 등록됩니다 | [ReceivablesService](backend-java/src/main/java/com/smallbiz/reconciliation/receivables/ReceivablesService.java)·[복구](mobile/src/pending-payment.ts) / [등록 테스트](backend-java/src/test/java/com/smallbiz/reconciliation/receivables/ReceivablesRegistrationIntegrationTest.java)·[복구 테스트](mobile/tests/pending-payment.test.ts) |

## 하지 않는 것

- `asOf`는 연체 판정일입니다. 과거 잔액을 재현하지 않습니다.
- 운영 배포·성능 수치·운영 백업/복구·iOS/Android 실기기는 검증하지 않았습니다.
- 제품의 AI 실행은 막혀 있습니다.

## 실행·테스트

[백엔드 환경 변수](backend-java/README.md)를 먼저 설정합니다. 개발 DB는 `reconciliation_dev`, 테스트는 `reconciliation_test`만 사용합니다.

```sh
(cd backend-java && bash gradlew bootRun)       # API 서버
(cd backend-java && bash gradlew clean build)   # 테스트 포함
(cd mobile && npm ci && npm test && npm run typecheck)
```

[Docker 실행](docs/DOCKER_LOCAL.md): 최초 비밀 파일 준비 후 `docker compose up -d --build --wait web`. 웹 주소는 `http://localhost:18080`입니다.

## 기술 스택과 검증 결과

[![CI](https://github.com/yeeunkim7/chagok-erp/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/yeeunkim7/chagok-erp/actions/workflows/ci.yml)

Java 21 · Spring Boot 4.1.1 · PostgreSQL 17 · Flyway V1~V14 · JPA/JdbcTemplate · Spring Security · Gradle 9.7.1 · Docker · GitHub Actions. [빌드 설정](backend-java/build.gradle)
Expo 58 / React Native 0.88.1 / TypeScript 6.0.3: API 검증용 클라이언트. [설정](mobile/package.json)

[ERD](docs/receivables-erd.md) · [아키텍처·호출 흐름](docs/architecture.md) · [설계 결정](docs/adr/0003-ar-erp-workflow.md)

검증 결과 · 2026-11-16: Java **220개**, 클라이언트 **26개** 통과(각 실패·오류·스킵 0), 타입 검사 통과. 테스트 DB Flyway **14개** 적용, Docker 백엔드·웹 기동 확인. 세부 실행 결과와 명령은 [검증 기록](docs/REPOSITORY_VALIDATION.md)에 있습니다.
같은 검사를 GitHub Actions에서 main 푸시와 PR마다 실행합니다.

## 개발 방식

개발자가 업무 규칙·범위·승인 기준을 정하고, AI 에이전트가 구현·테스트·독립 검토를 나눠 맡았습니다.
승인 게이트로 범위를 지키고, 구현과 검토를 분리하고, 결정 출처를 기록합니다. [테스트 DB 격리 가드](backend-java/src/test/java/com/smallbiz/reconciliation/vendor/TestDatabaseIsolation.java)가 개발 DB 사용을 막고, 검토당 모델 요청 5회·동시 하위 에이전트 2개 상한으로 비용을 통제합니다.
개발자는 핵심 코드 경로를 읽고 본인 PC에서 테스트 실행을 확인했으며, 청구 등록→입금 연결 흐름을 직접 수동 검증했습니다([사용자 확인 기록](docs/ai/DECISION_LOG.md#사용자-확인-사항)).
규칙은 [AGENTS.md](AGENTS.md), 결정과 작업 이력은 [결정 기록](docs/ai/DECISION_LOG.md)과 [작업 이력](docs/ai/AI_REVIEW_WORK.md)에 있습니다.

## 부록

- 기존 날짜별 입출금 대사: [docs/LEGACY_RECONCILIATION.md](docs/LEGACY_RECONCILIATION.md)
- AI 검토(현재 차단): [docs/ai/ai-review-ai.md](docs/ai/ai-review-ai.md)
- 후보 실행 사용량 제한: [docs/RECEIVABLES_USAGE.md](docs/RECEIVABLES_USAGE.md)
- 은행 CSV 가져오기: [docs/RECEIVABLES_IMPORT.md](docs/RECEIVABLES_IMPORT.md)
- 모바일 클라이언트: [mobile/README.md](mobile/README.md)
- Python 레거시: [legacy/python/README.md](legacy/python/README.md)
- Hermes·MCP 예제: [Hermes 조회 도구 실습](examples/hermes/chagok-local-api) · [로컬 MCP 서버 예제](examples/mcp/chagok-local-api)
