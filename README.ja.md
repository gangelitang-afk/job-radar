[简体中文](./README.md) · [English](./README.md#english-overview) · [日本語](./README.ja.md) · [한국어](./README.ko.md) · [Português (Brasil)](./README.pt-BR.md) · [Español](./README.es.md)

# job-radar · 応募先を見極める求人レーダー

気になる求人と、経験を生かせる求人を別々に評価できます。志望度と、求人要件に対する職務経歴の適合度をそれぞれ100点満点で採点し、既定では75点を境に、本命・挑戦・併願・保留の4つに分類します。点数は応募の優先順位を考えるための目安です。採用確率を予測するものではありません。

## インストール

Python 3.10 以上と FTS5 対応の SQLite が必要です。基本機能は標準ライブラリだけで動作します。DJI を利用する場合のみ `python -m pip install cryptography` を実行してください。

```sh
git clone https://github.com/gangelitang-afk/job-radar.git
cd job-radar
python scripts/job_radar_cli.py --data-dir ./job_radar_data init --presets Stripe OpenAI 美团 SHEIN
```

エージェントから使う場合は、下記のコマンドで Antigravity のスキルとしてインストールできます。プロジェクト単位ならコピー先を `.agents/skills/job-radar` に変更してください。CLI の例はリポジトリのルートから実行します。

```sh
git clone https://github.com/gangelitang-afk/job-radar.git ~/.gemini/config/skills/job-radar
```

Windows PowerShell

```powershell
$env:PYTHONUTF8 = "1"
git clone https://github.com/gangelitang-afk/job-radar.git "$env:USERPROFILE\.gemini\config\skills\job-radar"
```

## 求人の収集と比較

まず `job_radar_data/profile.json` を開き、`search_keywords` に検索語、`title_rules` に職種名、`fit_rules` に経験分野を設定します。[設定例](./examples/profile.example.json)を参考に、実績として説明できる内容と未確認の条件を分けてください。対象企業と優先度は `companies.json` で管理します。

```sh
python scripts/job_radar_cli.py --data-dir ./job_radar_data probe-ats --offline --url "https://boards.greenhouse.io/anthropic" --company Anthropic --tier 1 --add
python scripts/job_radar_cli.py --data-dir ./job_radar_data fetch --workers 3
python scripts/job_radar_cli.py --data-dir ./job_radar_data doctor
python scripts/job_radar_cli.py --data-dir ./job_radar_data nominate --limit 35 --unreviewed
```

`probe-ats --offline` は URL だけで採用管理システムを判別します。`fetch` は Greenhouse、Lever、Ashby、飛書（ATSX）、北森、MokaHR、美団などの公開求人を照会します。`doctor` の `partial` は一部取得、`rate-limited` はリクエスト数の制限です。どちらも募集終了を意味しません。

同じ会社の求人に繰り返し現れる定型文を除いてから `nominations.json` を作ります。担当者やエージェントが[判定基準](./references/scoring-and-judge-rubric.md)に沿って確認し、結果を `judgments.json` に保存した場合に限り `apply-judgments` を実行します。`report` は判定前でも使えます。

```sh
python scripts/job_radar_cli.py --data-dir ./job_radar_data apply-judgments
python scripts/job_radar_cli.py --data-dir ./job_radar_data report
python scripts/job_radar_cli.py --data-dir ./job_radar_data search "analytics"
python scripts/job_radar_cli.py --data-dir ./job_radar_data dismiss "Demo::42" --reason "duplicate"
```

SQLite で新着・更新・掲載終了の可能性を追跡します。`report` は Markdown レポート、オフラインで開ける HTML ダッシュボード、応募管理用の `pipeline_tracker.json` を出力します。`dismiss` では `Demo::42` を非表示にしたい求人のキーに置き換えてください。画面とレポートは主に中国語です。

ログインや画像認証が必要な場合は処理を止めます。自動応募は行いません。検索語は各社のサイトに送信されます。履歴書や作業フォルダーを公開リポジトリに含めないでください。

## オフラインテスト

```sh
python -m pip install pytest
python -m pytest -q tests
```

[MIT](./LICENSE) · [SKILL.md](./SKILL.md) · [ATS](./references/ats-discovery-guide.md) · [JSON](./references/ats-catalog.json)
