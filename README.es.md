[简体中文](./README.md) · [English](./README.md#english-overview) · [日本語](./README.ja.md) · [한국어](./README.ko.md) · [Português (Brasil)](./README.pt-BR.md) · [Español](./README.es.md)

# job-radar · Un radar para elegir a qué ofertas presentarte

¿Te atrae el puesto? ¿Encaja tu experiencia con lo que pide la empresa? job-radar puntúa cada aspecto por separado, de 0 a 100. El umbral inicial de 75 puntos en cada eje permite distinguir cuatro grupos de ofertas — prioritarias, ambiciosas, alternativas y de baja prioridad. Las puntuaciones orientan la búsqueda y no predicen la probabilidad de contratación.

## Instalación

Necesitas Python 3.10 o posterior y SQLite con FTS5. Las funciones principales utilizan la biblioteca estándar. Solo para consultar las ofertas de DJI hace falta ejecutar `python -m pip install cryptography`.

```sh
git clone https://github.com/gangelitang-afk/job-radar.git
cd job-radar
python scripts/job_radar_cli.py --data-dir ./job_radar_data init --presets Stripe OpenAI 美团 SHEIN
```

Si trabajas con un agente, puedes instalar la herramienta como habilidad global de Antigravity con el comando de tu sistema. Para limitarla a un proyecto, cambia la ruta de destino a `.agents/skills/job-radar`. Ejecuta los ejemplos de la CLI desde la raíz del repositorio.

```sh
git clone https://github.com/gangelitang-afk/job-radar.git ~/.gemini/config/skills/job-radar
```

Windows PowerShell

```powershell
$env:PYTHONUTF8 = "1"
git clone https://github.com/gangelitang-afk/job-radar.git "$env:USERPROFILE\.gemini\config\skills\job-radar"
```

## De la búsqueda a la selección

Abre `job_radar_data/profile.json` y sigue el [ejemplo de configuración](./examples/profile.example.json). Indica los términos de búsqueda en `search_keywords`, los puestos que te interesan en `title_rules` y la experiencia que puedes acreditar en `fit_rules`. Guarda las empresas y sus niveles de prioridad en `companies.json`.

```sh
python scripts/job_radar_cli.py --data-dir ./job_radar_data probe-ats --offline --url "https://boards.greenhouse.io/anthropic" --company Anthropic --tier 1 --add
python scripts/job_radar_cli.py --data-dir ./job_radar_data fetch --workers 3
python scripts/job_radar_cli.py --data-dir ./job_radar_data doctor
python scripts/job_radar_cli.py --data-dir ./job_radar_data nominate --limit 35 --unreviewed
```

`probe-ats --offline` reconoce la plataforma de selección a partir de la URL. `fetch` consulta ofertas públicas de Greenhouse, Lever, Ashby, Feishu (ATSX), Beisen, MokaHR y Meituan, entre otros. Comprueba el resultado de `doctor`. El estado `partial` indica que faltan datos y `rate-limited` que el portal ha limitado las solicitudes. Ambos pueden ocultar vacantes disponibles.

Antes de crear la preselección en `nominations.json`, la herramienta elimina frases genéricas que se repiten en varias ofertas de la misma empresa. Revisa las ofertas por tu cuenta o con un agente según los [criterios de evaluación](./references/scoring-and-judge-rubric.md). Ejecuta `apply-judgments` solo si ya has guardado la revisión en `judgments.json`. Puedes generar el informe con `report` en cualquier momento.

```sh
python scripts/job_radar_cli.py --data-dir ./job_radar_data apply-judgments
python scripts/job_radar_cli.py --data-dir ./job_radar_data report
python scripts/job_radar_cli.py --data-dir ./job_radar_data search "analytics"
python scripts/job_radar_cli.py --data-dir ./job_radar_data dismiss "Demo::42" --reason "duplicate"
```

El historial de SQLite permite identificar ofertas nuevas, cambios y posibles retiradas. `report` genera un informe en Markdown, un panel HTML que funciona sin conexión y un registro de candidaturas en `pipeline_tracker.json`. En `dismiss`, sustituye `Demo::42` por la clave de la oferta que quieras ocultar. La interfaz y los informes están principalmente en chino.

Los portales reciben los términos de búsqueda. La consulta se detiene si se exige iniciar sesión o resolver un CAPTCHA. La herramienta no envía candidaturas. Mantén tu currículum y tu carpeta de trabajo fuera del repositorio público.

## Pruebas sin conexión

```sh
python -m pip install pytest
python -m pytest -q tests
```

[MIT](./LICENSE) · [SKILL.md](./SKILL.md) · [ATS](./references/ats-discovery-guide.md) · [JSON](./references/ats-catalog.json)
