[简体中文](./README.md) · [English](./README.md#english-overview) · [日本語](./README.ja.md) · [한국어](./README.ko.md) · [Português (Brasil)](./README.pt-BR.md) · [Español](./README.es.md)

# job-radar · Acompanhe as vagas que fazem sentido para você

Uma vaga pode despertar seu interesse mesmo que você ainda não cumpra todos os requisitos. O job-radar avalia separadamente seu interesse e a compatibilidade do seu currículo com a vaga. Cada eixo vai de 0 a 100. Com o corte padrão de 75 pontos, as vagas se dividem em quatro grupos — prioridade, desafio, alternativa e baixa prioridade. A pontuação ajuda a organizar a busca e não estima a chance de contratação.

## Instalação

Use Python 3.10 ou superior com SQLite e FTS5. As funções principais usam apenas a biblioteca padrão. Para consultar a DJI, instale também `python -m pip install cryptography`.

```sh
git clone https://github.com/gangelitang-afk/job-radar.git
cd job-radar
python scripts/job_radar_cli.py --data-dir ./job_radar_data init --presets Stripe OpenAI 美团 SHEIN
```

Para usar o projeto como uma skill global do Antigravity, escolha o comando correspondente ao seu sistema. Para usar a skill em um só projeto, altere o destino para `.agents/skills/job-radar`. Execute os exemplos da CLI na raiz do repositório.

```sh
git clone https://github.com/gangelitang-afk/job-radar.git ~/.gemini/config/skills/job-radar
```

Windows PowerShell

```powershell
$env:PYTHONUTF8 = "1"
git clone https://github.com/gangelitang-afk/job-radar.git "$env:USERPROFILE\.gemini\config\skills\job-radar"
```

## Como buscar e analisar vagas

Edite `job_radar_data/profile.json` com base no [exemplo](./examples/profile.example.json). Defina os termos de busca em `search_keywords`, os cargos de interesse em `title_rules` e a experiência comprovada em `fit_rules`. Registre as empresas e a prioridade de cada uma em `companies.json`.

```sh
python scripts/job_radar_cli.py --data-dir ./job_radar_data probe-ats --offline --url "https://boards.greenhouse.io/anthropic" --company Anthropic --tier 1 --add
python scripts/job_radar_cli.py --data-dir ./job_radar_data fetch --workers 3
python scripts/job_radar_cli.py --data-dir ./job_radar_data doctor
python scripts/job_radar_cli.py --data-dir ./job_radar_data nominate --limit 35 --unreviewed
```

`probe-ats --offline` identifica a plataforma pelo endereço, sem abrir a página. `fetch` consulta as vagas públicas do Greenhouse, Lever, Ashby, Feishu (ATSX), Beisen, MokaHR e Meituan, entre outros. Confira o `doctor` antes de descartar uma empresa. `partial` indica uma consulta incompleta e `rate-limited` significa que o site limitou as requisições.

O sistema remove trechos padronizados que se repetem em várias vagas da mesma empresa e gera uma seleção em `nominations.json`. Revise as vagas por conta própria ou com um agente, seguindo os [critérios de avaliação](./references/scoring-and-judge-rubric.md). Execute `apply-judgments` somente depois de salvar a análise em `judgments.json`. Você já pode usar `report` antes dessa etapa.

```sh
python scripts/job_radar_cli.py --data-dir ./job_radar_data apply-judgments
python scripts/job_radar_cli.py --data-dir ./job_radar_data report
python scripts/job_radar_cli.py --data-dir ./job_radar_data search "analytics"
python scripts/job_radar_cli.py --data-dir ./job_radar_data dismiss "Demo::42" --reason "duplicate"
```

O histórico no SQLite destaca novas vagas, mudanças na descrição e possíveis encerramentos. `report` gera um relatório em Markdown, um painel HTML que funciona offline e o arquivo `pipeline_tracker.json` para acompanhar as candidaturas. Em `dismiss`, substitua `Demo::42` pelo identificador da vaga que deseja ocultar. A interface e os relatórios estão principalmente em chinês.

Os termos de busca são enviados aos portais das empresas. A consulta para ao encontrar uma exigência de login ou CAPTCHA. O programa não envia candidaturas. Mantenha o currículo e a pasta de trabalho fora do repositório público.

## Testes offline

```sh
python -m pip install pytest
python -m pytest -q tests
```

[MIT](./LICENSE) · [SKILL.md](./SKILL.md) · [ATS](./references/ats-discovery-guide.md) · [JSON](./references/ats-catalog.json)
