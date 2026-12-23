from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

pytest.importorskip("airflow.sdk", reason="Airflow is not installed")

DAG_FILE = Path(__file__).parents[1] / "airflow" / "dags" / "process_saved_pages.py"


def test_dag_structure() -> None:
    spec = importlib.util.spec_from_file_location("process_saved_pages_dag", DAG_FILE)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    dag = module.process_saved_pages()
    assert dag.dag_id == "process_saved_pages"
    assert dag.max_active_runs == 1
    assert {t.task_id: t.downstream_task_ids for t in dag.tasks} == {
        "find_new_pages": {"ingest_page"},
        "ingest_page": {"refresh_price_stats", "report_failed_pages"},
        "refresh_price_stats": set(),
        "report_failed_pages": set(),
    }
    assert dag.get_task("refresh_price_stats").trigger_rule == "all_done"
    assert dag.get_task("report_failed_pages").trigger_rule == "one_failed"
