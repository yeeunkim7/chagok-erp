# 차곡 로컬 MCP 조회 서버

기존 Java API의 미수금 요약을 stdio MCP 도구 하나로 조회한다. 제품의 AI 기능을 활성화하지 않으며 모델 API를 직접 호출하지 않는다.

## 설치와 준비

Python 3.10 이상이 필요하다. 공식 MCP Python SDK **2.3.0**을 고정했다(2026-11-24 PyPI 및 공식 SDK 문서 확인).

WSL Ubuntu에서 저장소 위치에 맞게 이동한다.

```bash
cd ~/projects/smallbiz-accounting-backend/examples/mcp/chagok-local-api
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
```

같은 WSL 환경에서 Java 서버의 `http://127.0.0.1:8080/health`에 접속할 수 있어야 한다. 주소는 코드에 고정되어 있다. Docker 기본 공개 포트 18091만 열려 있으면 이 예제는 연결되지 않는다. 기존 서버 설정을 임의 변경하지 말고 8080 실행 환경을 먼저 준비한다.

기존 실습에서 만든 `~/.config/chagok-lab/session.json`을 사용한다. 필수 필드는 `tenant_id`, `access_token`이다. 자격 파일은 저장소 밖에 보관하고 본인만 읽도록 한다. 토큰을 설정 예시·프롬프트·로그에 복사하지 않는다. 만료된 세션은 기존 로그인 절차로 다시 준비한다.

```bash
chmod 600 ~/.config/chagok-lab/session.json
.venv/bin/python server.py
```

마지막 명령이 입력을 기다리는 것은 정상이다. stdio는 MCP 클라이언트와 통신하는 용도이며 일반 채팅 입력창이 아니다. 직접 실행을 종료한 뒤 클라이언트에 등록한다.

## Claude Desktop 등록 예시 — Windows + WSL

Claude Desktop의 개발자 설정에서 MCP 설정 파일을 열어 다음 항목을 병합한다. 기존 서버 설정을 덮어쓰지 않는다. `<USER>`와 저장소 경로를 본인 환경으로 바꾼다. Ubuntu 배포 이름이 다르면 함께 바꾼다.

```json
{
  "mcpServers": {
    "chagok-local": {
      "command": "wsl.exe",
      "args": [
        "-d", "Ubuntu", "--",
        "/home/<USER>/projects/smallbiz-accounting-backend/examples/mcp/chagok-local-api/.venv/bin/python",
        "/home/<USER>/projects/smallbiz-accounting-backend/examples/mcp/chagok-local-api/server.py"
      ]
    }
  }
}
```

Desktop을 다시 시작해 도구 목록을 확인한다. 이 등록 예시는 사용자 PC에서 검증해야 한다.

## Codex 등록 예시 — WSL

WSL에서 실행하는 Codex의 `~/.codex/config.toml`에 추가한다. 경로는 절대 경로로 지정한다. Windows에서 실행하는 Codex에는 위와 같이 `wsl.exe`를 실행하는 방식이 필요하다.

```toml
[mcp_servers.chagok_local]
command = "/home/<USER>/projects/smallbiz-accounting-backend/examples/mcp/chagok-local-api/.venv/bin/python"
args = ["/home/<USER>/projects/smallbiz-accounting-backend/examples/mcp/chagok-local-api/server.py"]
```

Codex를 다시 시작해 MCP 연결 상태와 도구 목록을 확인한다. 클라이언트 설정에 토큰 환경 변수를 넣지 않는다.

## 조회와 통제

도구 이름은 `chagok_receivables_summary`, 입력은 `as_of`(YYYY-MM-DD) 하나뿐이다. tenant·토큰·URL을 모델이 지정할 수 없다.

- 고정 주소에 GET만 사용한다. 환경 프록시·리다이렉트·자동 재시도는 사용하지 않는다.
- HTTP timeout은 10초이며 응답은 64KiB까지 읽는다.
- 반환 필드 허용 목록을 적용하고 서버 오류 본문과 토큰은 반환하지 않는다.
- 금액은 Java가 반환한 십진 문자열 그대로 전달한다.
- DATA와 NO_DATA를 구분한다. 잔액 0인 거래는 자료 없음이 아니다.
- AUTH_REQUIRED, ACCESS_DENIED, UPSTREAM_* 오류를 구분한다. 잘못된 날짜는 INVALID_DATE다.

현재 원장 조회이며 as_of는 연체 판정 기준일이다. 해당 날짜의 거래만 조회하거나 과거 잔액을 재현하지 않는다. 개별 거래 매칭 여부도 요약만으로 판단하지 않는다.

**현재 세션 토큰 자체는 서버에서 쓰기 권한도 가진다.** 이 예제의 GET 제한은 서버의 조회 전용 권한을 대신하지 않는다. 서버 권한 분리는 [ADR 초안](../../../docs/adr/0004-mcp-readonly-access.md)의 후속 승인 대상이다.

실습 질문:

> chagok_receivables_summary로 as_of=2026-11-04를 조회해 줘. 반환된 청구액·확정 배분액·미수금과 근거 API를 설명하고 현재 원장 조회라는 범위를 밝혀 줘. 자료가 없으면 미입금이나 미업로드라고 추측하지 마.

## 검증 상태

2026-11-24 에이전트가 클라우드의 별도 venv에서 실행했다. 아래는 사용자 설치 경로 기준의 동일한 테스트 명령이다:

```bash
.venv/bin/python -m unittest discover -s . -p 'test_*.py' -v
```

- HTTP 모의 테스트 12개와 실제 SDK stdio 프로토콜 테스트 1개, 총 **13개 통과**.
- stdio 초기화·도구 목록·정상 호출·잘못된 날짜·추가 인자 거절 확인. HTTP와 자격 파일은 모두 모의 처리했다.
- 기존 Hermes의 HTTP 검증 로직을 보존했다. Hermes 설치·코드는 변경하지 않았다.
- 샌드박스 제한 실행에서는 stdio 시간 초과가 발생했다. 실행 권한을 허용한 동일 테스트는 통과했고 독립 검토에서도 재현됐다.
- 실제 Java 서버 연결, 실제 모델·유료 API 호출, Claude Desktop/Codex 등록은 이 검증에 포함하지 않았다.

사용자 PC에서 확인할 순서:

1. 서버·세션을 준비하고 MCP 등록 후 도구가 하나 보이는지 확인한다.
2. 위 실습 질문으로 실제 조회를 한 번 수행해 Java 반환 금액과 근거를 확인한다.
3. `as_of=2026-02-30`으로 한 번 호출해 INVALID_DATE인지 확인한다.

모델 사용 비용·구독 한도는 등록한 클라이언트 정책을 따른다. 자동 테스트에서는 모델을 호출하지 않는다.

## 공식 참고 자료

- [MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk)
- [PyPI mcp 2.3.0](https://pypi.org/project/mcp/2.3.0/)
- [MCP 로컬 서버 연결 안내](https://modelcontextprotocol.io/docs/develop/connect-local-servers)
- [Codex MCP 설정](https://developers.openai.com/codex/mcp)

SDK 버전·API는 공식 SDK와 PyPI, Codex 설정 키는 공식 저장소의 config.schema.json으로 확인했다. 실제 클라이언트 UI와 등록 동작은 위 PC 확인 항목으로 남긴다.
