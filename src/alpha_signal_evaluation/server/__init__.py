"""REST API サーバー（FastAPI）。

CLI（``alpha-eval``）の各コマンドを REST API にしたもの。FastAPI アプリケーション ``app`` を
公開する。実装は ``server.main`` にあり、評価のロジックはすべて ``api`` に委ねる。
依存は extra ``server``（``uv sync --extra server``）。
"""

from .main import app

__all__ = ["app"]
