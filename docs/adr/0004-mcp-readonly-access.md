# ADR 0004 초안 — 로컬 MCP 조회 권한

상태: **설계 제안, 미승인·미구현**. 확인일: 2026-11-24.

## 현재 경계

1단계는 examples/mcp/chagok-local-api의 stdio 조회 예제만 추가한다. Java·DB·기존 Hermes에는 변경이 없다. HTTP 어댑터는 Hermes의 lookup을 복사해 독립적으로 보관한다. 공통화는 중복 유지보수를 줄이지만 기존 Hermes 설치/import 경로를 바꾸므로 이번에는 보류한다. 수정 시 양쪽 통제 테스트를 함께 확인한다.

현재 AuthService.authenticate/requireActiveSession은 app_session의 만료·폐기를 검사하며 scope는 없다. AccountPrincipal에는 accountId/login/sessionHash만 있고 TenantAccess.require가 현재 membership을 확인한다. 따라서 session.json의 토큰은 서버 관점에서 쓰기도 가능하다. MCP의 GET 제한과 도구 readOnlyHint는 서버 권한 제한을 대신하지 않는다. 토큰을 다른 클라이언트에서 사용하면 쓰기가 가능한 한계가 남는다.

ReadOnlyReviewQueries의 summary/business/bank/uploads 네 조회는 tenant 조건 없는 기존 전역 대사 조회다. MCP에 노출하지 않는다. AiAccessPolicy의 fail-closed 차단과 FREE/STANDARD/PRO 경계는 그대로 유지한다. 아래 권한을 구현하더라도 제품 AI 실행 허용으로 해석하지 않는다.

## 서버에서 강제하는 대안

| 대안 | 방식 | 장점 | 비용·위험 |
| --- | --- | --- | --- |
| A. app_session 확장 | 기존 세션에 credential 종류·scope·bound tenant 추가 | 인증 테이블 재사용 | 일반 로그인/세션 발급·폐기와 MCP 수명이 결합됨. 기존 토큰에 잘못된 기본 scope를 부여하지 않도록 이행 필요 |
| B. 별도 위임 토큰 — 권장 | 새로운 app_read_token에 해시·계정·고정 tenant·scope·만료·폐기를 저장 | 일반 세션과 별도 발급/폐기, tenant와 최소 권한 명확 | Principal과 필터·서비스 권한 검사를 함께 바꿔야 함 |
| C. 외부 OAuth2 공급자 | audience·scope가 있는 액세스 토큰 검증 | 표준 발급·수명 관리와 확장성 | 외부 의존성·설정·키 회전·로컬 PC 운용 부담. 현재 예제 규모에는 과함 |

권장 B: `receivables:read` 한 scope, 한 tenant, 유효한 계정과 membership에 묶인 단기 토큰. 일반 로그인 세션으로만 발급·폐기하고 MCP 자체에는 발급·갱신·폐기 도구를 제공하지 않는다. 발급 화면·API는 후속 승인 범위다. 최초 기본 수명은 1시간 제안이며 자동 갱신은 하지 않는다. 토큰 원문은 발급 시 한 번만 반환하고 저장소·로그에 남기지 않는다. MCP는 같은 session.json 형식으로 사용자가 교체한 토큰을 읽는다.

## 권한 검사와 DB 변경 제안

- 인증 필터에서 일반 세션과 위임 토큰을 구분하고 Principal에 credential 종류, 고정 tenant, scope를 부여한다. 위임 토큰에는 세션 조회 실패 시 권한을 넓히는 fallback을 두지 않는다.
- 위임 토큰은 허용한 GET 경로만 접근한다. 단순히 모든 GET 허용은 하지 않는다. 그 밖의 API, 모든 업무 쓰기, 제품 ai-review 경로는 403으로 차단한다.
- TenantAccess와 서비스 진입점에서도 만료·폐기·현재 membership·bound tenant·필요 권한을 재검사한다. MVC 필터를 거치지 않는 서비스 호출도 테스트한다. 로그아웃/토큰 폐기 등 관리 동작을 MCP에 허용하지 않는다.
- membership 복합 FK는 물리 삭제를 제한할 수 있다. 권장안은 membership 제거 시 관련 위임 토큰을 먼저 폐기하고, 이후 보존·정리 정책에 따라 처리하는 것이다. 단순 revoked_at 갱신만으로 FK가 해제되지는 않으므로 물리 삭제가 필요하면 토큰 이력의 별도 보관 또는 FK 구조 변경을 추가 설계한다. 자동 CASCADE 삭제는 이번 초안에서 채택하지 않는다.
- 기존 일반 세션의 로그인·등록·확정 기능은 유지한다. 권한 검사는 별도 서버 정책이며 도구 입력으로 scope/tenant를 받지 않는다.
- 필요한 새 Flyway는 **V15__readonly_delegated_tokens.sql 제안**이다. 구현 시 최신 번호를 다시 확인하며 V1~V14는 수정하지 않는다. app_read_token의 token_hash PK, account_id, tenant_id, scope, created_at_epoch, expires_at_epoch, revoked_at_epoch 및 만료/check 제약을 설계한다. app_membership(account_id,tenant_id) 복합 FK를 사용해 귀속을 보호하고 유효성 검사로 membership 폐기를 반영한다. 기존 세션에 위임 권한을 자동 부여하지 않는다.
- 토큰 폐기 후 이미 실행 중인 트랜잭션까지 소급 중단하는 것은 보장하지 않는다. 다음 요청 및 서비스 검사 시 거절하는 경계를 문서화한다.

예상 영향 파일(변경 없음): account/AccountPrincipal.java, AuthService.java, AccountSecurityConfiguration.java, TenantAccess.java 및 별도 위임 토큰 발급/검증 서비스·컨트롤러. receivables의 등록/배분/취소/CSV/후보 생성 서비스에는 쓰기 권한 재검사 필요. 인증·tenant 격리 통합 테스트와 새 V15가 필요하다. AiAccessPolicy.java는 차단 유지 검증 대상이다.

## 추가 도구 후보와 실제 기존 GET 계약

경로의 tenant는 로컬 자격 파일에서만 고정한다. 모든 응답에 tenant/식별자/타입 검증과 allowlist, 64KiB 상한, 시간 제한을 적용한다. 아래는 제안이며 도구를 추가하지 않았다.

### 미결·연체 청구 목록

기존 `GET /api/v1/tenants/{tenant}/receivables/ledger?asOf=YYYY-MM-DD&status=OPEN&page=0&size=10`을 재사용한다. OPEN은 잔액이 있는 청구이며, 연체 목록은 `dueTo`에 asOf 전날을 지정한다(날짜 경계 검증 필요). 금액·연체 구간은 Java 계산 결과를 그대로 반환한다. 새 목록 API나 청구별 잔액 N+1 조회는 필요하지 않다.

허용 필드 제안: tenantId/asOf/allocationState/items/page/size/hasNext/totals. items에는 invoiceId/counterpartyId/amount/allocatedAmount/outstandingAmount/issueDate/dueDate/status/daysOverdue/agingBucket을 허용한다. totals에는 invoiceCount/invoiceAmount/allocatedAmount/outstandingAmount/overdueAmount/notDueAmount/overdue1To30Amount/overdue31To60Amount/overdue61To90Amount/overdueOver90Amount를 허용한다. counterpartyCode/counterpartyName/invoiceNumber와 filters의 자유 검색 문자열은 초기에는 제외한다.

도구 호출당 GET 1회, 페이지 크기 최대10, 자동 페이지 순회·재시도 없음으로 제안한다. hasNext를 반환해 부분 목록을 전체로 오인하지 않게 한다. 서비스는 읽기 전용 REPEATABLE_READ 트랜잭션에서 totals와 items를 조회하므로 한 응답 내 동일 스냅샷을 사용한다. 다음 페이지 요청까지 같은 스냅샷은 보장하지 않는다. `asOf`는 현재 원장의 연체 판정일이며 과거 잔액 재현이 아니다.

### 배분 이력

기존 `GET /api/v1/tenants/{tenant}/allocations?page=0&size=20`와 `/allocations/{id}`를 재사용한다. 허용 필드: 페이지 items/page/size/hasNext; 배분 id/tenantId/version/status/createdAt; lines의 id/paymentId/invoiceId/amount; cancellation의 id/createdAt; audit의 id/eventType/version/cancellationId/createdAt. reason·createdBy 등 자유문자/행위자 정보는 초기에는 제외한다. model 입력 id는 UUID로 검증하고 tenant 경로는 바꾸지 못한다. audit 식별자로 확인·취소 근거를 제시하되 현재 상태와 과거 확정 시점 응답을 구분한다. 페이지 크기 최대10, 자동 다음 페이지/재시도 없음을 제안한다.

근거: ReceivablesQueryController/ReceivablesQueryService의 ledger 및 Ledger/Item/Totals 레코드, AllocationController 및 AllocationService의 invoiceBalance/list/get과 InvoiceBalance/AllocationResponse/AuditResponse 레코드.

## 검증 계획

1. 전용 reconciliation_test에서만 새 migration 적용·기존 로그인 회귀 확인. 개발 DB 가드 유지.
2. 조회 토큰으로 허용 GET 성공, 다른 tenant·만료·폐기·membership 제거·unknown scope 거절.
3. POST 등록·후보 생성·배분·취소·CSV와 미허용 GET/제품AI 경로 거절 및 DB 변경 0건 확인.
4. HTTP 필터 외 서비스 직접 호출도 거절. 기존 세션 기능은 그대로 동작.
5. MCP 추가 인자/url/tenant/token 주입, 프록시/리다이렉트, 지연·크기·타입·자유문자 누출 모의 테스트.
6. 부분 페이지와 조회 중 상태 변경을 완료/NO_DATA로 오표시하지 않는지 확인. 금액과 근거 식별자는 Java 반환값 대조.
7. 실제 모델·유료 API 없이 MCP 클라이언트 프로토콜 검증, 독립 코드 검토 후 사용자 PC 확인.

## 사용자 결정이 필요한 사항

1. 별도 위임 토큰(B)을 채택할지, 기존 세션 확장(A)을 선택할지.
2. 한 tenant·조회 scope·기본 1시간·자동 갱신 없음 정책을 승인할지.
3. 발급/폐기를 개발자용 로컬 절차로 먼저 만들지, 사용자 화면까지 포함할지.
4. 기존 ledger를 미결·연체 도구에 재사용하고 페이지당 10건 및 거래처명·청구번호 제외 정책을 적용할지.
5. 배분 이력의 사유·처리자 정보는 초기 allowlist에서 제외할지.

이 문서는 선택지와 영향 분석이며 구현 승인이나 실제 서버의 읽기 전용 토큰 보장을 뜻하지 않는다.
