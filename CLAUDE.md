# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## 프로젝트 규칙

이 저장소의 모든 협업·승인·업무·데이터·보안·AI API 규칙은 아래 `AGENTS.md`를 그대로 따른다. 이 파일은 규칙을 복사하거나 재정의하지 않으며, 내용이 충돌하면 `AGENTS.md`가 우선한다. 아래 절은 명령과 코드 구조만 설명한다.

@AGENTS.md

## 저장소 구성

- `backend-java/` — 실행 단위인 Spring Boot API (Java 21, Spring Boot 4.1.1, Gradle 9.7.1, PostgreSQL 17, Flyway).
- `mobile/` — Expo/React Native/TypeScript 클라이언트. API 검증용이며 금액·잔액 최종 값은 서버 응답을 사용한다.
- `docs/` — 기능 계약(`RECEIVABLES_*.md`), 검토 기록(`*-review.md`), ERD, `architecture.md`, ADR(`docs/adr/`), AI 작업 이력(`docs/ai/`).
- `examples/hermes`, `examples/mcp` — 로컬 읽기 전용 조회 도구 실습. 제품 기능이 아니다.
- `legacy/python` — 이전 Python 구현. `scripts/` — CI·백업·브라우저 검증 스크립트.

## 명령

백엔드(`backend-java/`에서 실행):

```sh
bash gradlew bootRun                 # DB_URL / DB_USERNAME / DB_PASSWORD 필요 (reconciliation_dev)
bash gradlew clean build             # 전체 테스트 포함
bash gradlew test --tests com.smallbiz.reconciliation.receivables.allocation.AllocationIntegrationTest   # 단일 테스트 클래스
bash gradlew test --tests 'com.smallbiz.reconciliation.receivables.allocation.AllocationIntegrationTest.methodName'
bash gradlew test --tests com.smallbiz.reconciliation.vendor.TestDatabaseIsolationTest   # DB 없이 가드만 검사
```

- 통합 테스트는 실제 PostgreSQL이 필요하다: `TEST_DB_URL`(DB 이름은 정확히 `reconciliation_test`), `TEST_DB_USERNAME`, `TEST_DB_PASSWORD`. H2는 쓰지 않는다. 값이 없으면 테스트 실패가 정상이다.
- `TestDatabaseIsolation`/`RejectDevelopmentDatabaseInitializer` 가드가 DB 이름·허용 쿼리 옵션(`sslmode`, `connectTimeout`, `socketTimeout`)·DataSource 설정을 검사한다.
- `build.gradle`의 test 태스크는 `AI_API_KEY`를 빈 값으로 강제한다.
- 레거시 전역 대사 화면은 `--spring.profiles.active=legacy-dev --app.legacy.enabled=true`를 함께 줄 때만 열린다(격리된 로컬 개발 전용).
- 테스트 보고서: `backend-java/build/reports/tests/test/index.html`.

모바일(`mobile/`에서 실행): `npm ci && npm test && npm run typecheck`. 테스트는 `node --experimental-transform-types`로 `tests/*.test.ts`를 직접 실행한다.

Docker: `docker compose up -d --build --wait web` (최초 비밀 파일 준비는 `docs/DOCKER_LOCAL.md`, 웹 `http://localhost:18080`).

CI(`.github/workflows/ci.yml`): 일회용 Postgres 서비스에 `scripts/ci/init-test-db.sh`로 테스트 DB를 만들고 `clean build` → `scripts/ci/verify-flyway.py` → 결과 요약. 모바일 job은 Node 24에서 test·typecheck.

## 아키텍처 요점

같은 PostgreSQL 안에 서로 섞으면 안 되는 두 모듈이 있다.

1. **기존 전역 대사(V1–V7)** — `vendor`, `upload`, `reconciliation`, `aireview` 패키지. 날짜별 입출금 합계 대사, `business_event`/`daily_review`. `ReconciliationQueryService → ReconciliationAggregationRepository` 구조. 기본 서버에서는 차단되고 legacy opt-in에서만 노출된다.
2. **tenant 미수금(AR) 보조원장(V8–V14)** — `account`(V8 계정·tenant·membership·session), `receivables`(V9 등록, V14 청구 취소), `receivables/allocation`(V10 배분 원장), `receivables/matching`(V11 후보 실행, V13 월 사용량), `receivables/bankimport`(V12 CSV 원본 추적).

AR 모듈의 공통 패턴(새 코드도 이를 따른다):

- 계층은 `Controller → Service → JdbcTemplate SQL`. Repository/JPA 엔티티 계층이 없다. JPA는 `validate`만 한다. 스키마 변경은 항상 새 Flyway 버전 추가로 하고 기존 V 파일은 수정하지 않는다.
- 경로는 `/api/v1/tenants/{tenantId}/...`. Service가 `TenantAccess`로 세션·membership을 다시 검사하고, DB는 tenant 복합 FK로 교차 tenant 참조를 막는다.
- 금액은 `BIGINT` 원화 정수, Java에서는 `BigInteger`로 비교, API에서는 문자열로 전송한다.
- 쓰기 명령은 `TransactionTemplate` 한 트랜잭션에서 idempotency command(tenant·operation 범위 키 + 정규화 요청 hash) → 부모 행 잠금 → 잔액 재검사 → 결과·감사 기록을 함께 처리한다. 같은 키 재전송은 당시 결과 snapshot을 재생하며, 현재 상태는 별도 GET이다.
- 배분 잠금 순서는 입금 ID 순 → 청구 ID 순. 청구 취소도 같은 청구 부모 잠금으로 배분 확정과 직렬화한다.
- 정정은 덮어쓰기가 아니라 사실 추가(배분 취소·청구 취소·대체 청구 연결)다. 배분 취소는 묶음 단위이며 원본·line·감사 이력을 보존한다.
- 매칭 실행은 후보 snapshot을 저장할 뿐 잔액을 바꾸지 않는다. 사용자가 확정해야 배분이 생긴다. `UsageService`는 `Propagation.MANDATORY`로 `MatchingService` 트랜잭션에 참여해 성공 commit에만 사용량을 늘린다(월 경계는 DB 시각 Asia/Seoul).
- 다중 SQL 읽기(상세·목록·`ReceivablesQueryService` 원장 조회)는 read-only `REPEATABLE_READ`로 합계와 페이지를 같은 snapshot에서 읽는다. `asOf`는 연체 판정일이며 과거 잔액 재현이 아니다.

세부 계약은 해당 `docs/RECEIVABLES_*.md`, 테이블은 `docs/receivables-erd.md`, 트랜잭션 흐름은 `docs/architecture.md`, 업무 경계와 진행 순서는 `docs/adr/0003-ar-erp-workflow.md`를 본다.

## 실행 환경

- 환경은 Windows이며 백엔드 README의 기동·테스트 예시는 PowerShell 기준(`.\gradlew.bat`)이다. Git Bash에서는 `bash gradlew`를 쓴다.
