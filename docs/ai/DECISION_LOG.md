# 결정 출처 기록

2026-11-16 사용자 확인을 반영했다. 아래 확인일은 실행일이나 과거 개별 승인일을 새로 확정하는 날짜가 아니다. 출처는 `사용자 지시` / `AI 제안·사용자 채택` / `AI 제안·기존 구현` / `확인 필요`로 구분한다.

## 사용자 확인 사항

- 개발자는 핵심 코드 경로를 직접 읽었고 본인 PC에서 Hermes 에이전트로 테스트 실행을 확인했다. 청구 등록 → 입금 연결 흐름도 직접 수동 검증했다. 이 확인으로 모든 코드·기기·운영 시나리오 검증 완료를 주장하지 않는다.
- 원본 보존, 취소·정정의 별도 기록, 후보와 사람 확정 분리는 개발자의 회계·정산 실무 경험에서 나온 요구이며 개발자가 정한 규칙이다.
- 부모 행 정렬 잠금과 잠금 후 잔액 재검사, 멱등 명령의 단일 트랜잭션 저장, 신규 AR의 JdbcTemplate 사용은 AI가 제안하고 개발자가 채택했다.
- 임의 확장 금지와 승인 게이트는 개발자가 범위 이탈을 예방하려고 미리 정했다.
- 검토당 모델 요청 5회, 동시 하위 에이전트 최대 2개는 토큰 소모가 빨라 비용을 통제하려고 개발자가 정했다.

## 결정 표

| 결정 내용 | 결정 출처 | 근거 문서 경로 |
| --- | --- | --- |
| 기존 전역 대사와 별도 tenant AR 도메인 유지 | 사용자 지시 | [AGENTS](../../AGENTS.md), [ADR 0002](../adr/0002-receivables-decisions.md) |
| 정합성 업무 규칙: 원본 보존, 취소·정정 별도 기록, 후보와 사람 확정 분리 | 사용자 지시 | 회계·정산 실무 경험에 따른 [사용자 확인](#사용자-확인-사항), [ADR 0002](../adr/0002-receivables-decisions.md) |
| 부모 행 정렬 잠금 + 잠금 후 잔액 재검사 | AI 제안·사용자 채택 | [사용자 확인](#사용자-확인-사항), [AllocationService](../../backend-java/src/main/java/com/smallbiz/reconciliation/receivables/allocation/AllocationService.java) |
| 멱등 명령·원장·감사 결과를 단일 트랜잭션에서 저장 | AI 제안·사용자 채택 | [사용자 확인](#사용자-확인-사항), [배분 계약](../RECEIVABLES_ALLOCATION.md) |
| 신규 AR에 JdbcTemplate 사용 | AI 제안·사용자 채택 | [사용자 확인](#사용자-확인-사항), [ReceivablesService](../../backend-java/src/main/java/com/smallbiz/reconciliation/receivables/ReceivablesService.java) |
| 에이전트 임의 확장 금지·업무/DB/아키텍처 승인 게이트 | 사용자 지시 | 범위 이탈 예방 목적의 [사용자 확인](#사용자-확인-사항), [AGENTS](../../AGENTS.md) |
| 검토당 모델 요청 5회·동시 하위 에이전트 최대 2개 | 사용자 지시 | 비용 통제 목적의 [사용자 확인](#사용자-확인-사항), [AGENTS](../../AGENTS.md) |
| 입금 등록 응답 유실 복구 대안 A 구현 | AI 제안·사용자 채택 | [ADR 0002](../adr/0002-receivables-decisions.md) |
| 세부 배분 테이블·키별 과거 개별 승인 내역 | 확인 필요 | 이번 확인은 각 스키마 세부 결정까지 열거하지 않음. [ADR 0002](../adr/0002-receivables-decisions.md) |
| 로컬 MCP 조회 서버 예제 추가 | 사용자 지시 | [예제](../../examples/mcp/chagok-local-api), [조회 권한 설계 초안](../adr/0004-mcp-readonly-access.md) |
| 매출채권 쓰기 트랜잭션 잠금 대기 제한, 전용 503 및 컨트롤러 6곳의 안전한 공통 로그 | AI 제안·사용자 채택 | [잠금과 오류 기록](../adr/0002-receivables-decisions.md#5-잠금-대기-제한과-저장소-오류-기록) |
| 원장 정합성 손상 503을 ERROR로 기록 | 독립 검토(Claude) 의견·사용자 채택 | Allocation 불변식, 원장 조회 invalid 판정, Matching 저장소 불변식 |
| 오류 위치에 첫 `com.smallbiz` 스택 프레임 한 줄 기록 | 독립 검토(Claude) 의견·사용자 채택 | [공통 로그](../../backend-java/src/main/java/com/smallbiz/reconciliation/receivables/ReceivablesStorageErrors.java) |
| 기본 2000ms 설정과 허용 범위 검증, 트랜잭션 내부 바인딩 `set_config` | 독립 검토(Claude) 의견·사용자 채택 | [잠금 설정](../../backend-java/src/main/java/com/smallbiz/reconciliation/receivables/ReceivablesLockTimeout.java) |
| 가져오기 잠금과 동일 사업장의 수동 입금 경합을 구현 전에 검증 | 독립 검토(Claude) 의견·사용자 채택 | Claude가 문제를 제기했다. Codex가 PostgreSQL 17에서 실제 가져오기와 수동 입금으로 재현했다. |
| 잠금 시간 초과 응답에 `Retry-After: 1` 추가 | 독립 검토(Claude) 의견·사용자 채택 | [503 응답](../../backend-java/src/main/java/com/smallbiz/reconciliation/receivables/ReceivablesStorageErrors.java) |
| CSV 가져오기의 사업장 행 잠금만 `FOR NO KEY UPDATE`로 변경 | AI 제안·사용자 채택 | [가져오기 구현](../../backend-java/src/main/java/com/smallbiz/reconciliation/receivables/bankimport/BankImportService.java), [동시성 회귀 테스트](../../backend-java/src/test/java/com/smallbiz/reconciliation/receivables/bankimport/BankImportIntegrationTest.java) |
| SQL 오류(`42xxx`, `sql_error`)를 ERROR로 기록 | 독립 검토(Claude) 의견·사용자 채택 | [공통 로그](../../backend-java/src/main/java/com/smallbiz/reconciliation/receivables/ReceivablesStorageErrors.java) |
