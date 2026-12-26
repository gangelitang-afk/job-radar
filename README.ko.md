[简体中文](./README.md) · [English](./README.md#english-overview) · [日本語](./README.ja.md) · [한국어](./README.ko.md) · [Português (Brasil)](./README.pt-BR.md) · [Español](./README.es.md)

# job-radar · 지원할 공고를 고르는 채용 레이더

가고 싶은 회사와 내 경력을 잘 살릴 수 있는 자리를 구분해 보세요. 지원 의향과 직무 적합도를 각각 100점 만점으로 평가합니다. 기본 기준은 두 항목 모두 75점이며, 결과를 우선 지원·도전·대안·보류로 나눕니다. 적합도는 공고를 검토할 순서를 정하는 지표입니다. 실제 합격 확률을 뜻하지 않습니다.

## 설치

Python 3.10 이상과 FTS5를 지원하는 SQLite가 필요합니다. 기본 기능은 표준 라이브러리만 사용합니다. DJI 공고를 조회할 때만 `python -m pip install cryptography`를 실행하세요.

```sh
git clone https://github.com/gangelitang-afk/job-radar.git
cd job-radar
python scripts/job_radar_cli.py --data-dir ./job_radar_data init --presets Stripe OpenAI 美团 SHEIN
```

에이전트에서 사용하려면 아래처럼 Antigravity 전역 스킬로 설치하세요. 한 프로젝트에서만 쓸 때는 대상 경로를 `.agents/skills/job-radar`로 바꾸면 됩니다. CLI 예시는 저장소 최상위 폴더에서 실행하세요.

```sh
git clone https://github.com/gangelitang-afk/job-radar.git ~/.gemini/config/skills/job-radar
```

Windows PowerShell

```powershell
$env:PYTHONUTF8 = "1"
git clone https://github.com/gangelitang-afk/job-radar.git "$env:USERPROFILE\.gemini\config\skills\job-radar"
```

## 공고 수집부터 검토까지

`job_radar_data/profile.json`에서 `search_keywords`에 검색어를, `title_rules`에 직무명 기준을, `fit_rules`에 경력과 역량을 입력하세요. [설정 예시](./examples/profile.example.json)를 참고해 입증할 수 있는 경험과 확인이 필요한 조건을 구분하세요. 회사별 채용 페이지와 우선순위는 `companies.json`에 저장합니다.

```sh
python scripts/job_radar_cli.py --data-dir ./job_radar_data probe-ats --offline --url "https://boards.greenhouse.io/anthropic" --company Anthropic --tier 1 --add
python scripts/job_radar_cli.py --data-dir ./job_radar_data fetch --workers 3
python scripts/job_radar_cli.py --data-dir ./job_radar_data doctor
python scripts/job_radar_cli.py --data-dir ./job_radar_data nominate --limit 35 --unreviewed
```

`probe-ats --offline`은 URL만으로 채용 시스템을 식별합니다. `fetch`는 Greenhouse, Lever, Ashby, Feishu(ATSX), Beisen, MokaHR, 메이퇀 등의 공개 공고를 조회합니다. `doctor`에서 `partial`은 일부만 수집된 상태이고 `rate-limited`는 요청이 제한된 상태입니다. 두 경우 모두 채용이 끝났다고 판단하기 어렵습니다.

같은 회사의 여러 공고에 반복되는 상투적인 문구를 걸러 내고 후보를 `nominations.json`에 저장합니다. 직접 또는 에이전트와 함께 [검토 기준](./references/scoring-and-judge-rubric.md)에 따라 검토한 뒤 `judgments.json`을 작성한 경우에만 `apply-judgments`를 실행하세요. 검토 전에도 `report`를 실행할 수 있습니다.

```sh
python scripts/job_radar_cli.py --data-dir ./job_radar_data apply-judgments
python scripts/job_radar_cli.py --data-dir ./job_radar_data report
python scripts/job_radar_cli.py --data-dir ./job_radar_data search "analytics"
python scripts/job_radar_cli.py --data-dir ./job_radar_data dismiss "Demo::42" --reason "duplicate"
```

SQLite에 신규 공고, 내용 변경, 마감 여부를 확인할 공고를 기록합니다. `report`는 Markdown 보고서와 오프라인 HTML 대시보드, 지원 기록용 `pipeline_tracker.json`을 생성합니다. `dismiss`의 `Demo::42`는 숨길 공고의 키로 바꾸세요. 화면과 보고서의 기본 언어는 중국어입니다.

검색어는 각 회사 채용 사이트로 전송됩니다. 로그인이나 사람 인증이 필요하면 조회를 중단하며 자동으로 지원하지 않습니다. 이력서와 작업 폴더는 공개 저장소에 올리지 마세요.

## 오프라인 테스트

```sh
python -m pip install pytest
python -m pytest -q tests
```

[MIT](./LICENSE) · [SKILL.md](./SKILL.md) · [ATS](./references/ats-discovery-guide.md) · [JSON](./references/ats-catalog.json)
