
import sqlite3
from pathlib import Path


# 1. SQLite 데이터베이스 저장 위치
DB_PATH = Path("/app/data/local/safety.db")


# 2. 데이터베이스 연결
with sqlite3.connect(DB_PATH) as conn:

    # 직원 정보 테이블
    conn.execute("""
        CREATE TABLE IF NOT EXISTS workers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL UNIQUE,
            helmet_status TEXT NOT NULL DEFAULT '확인 불가',
            active INTEGER NOT NULL DEFAULT 1
        )
    """)

    # 안전모 점검 기록 테이블
    conn.execute("""
        CREATE TABLE IF NOT EXISTS inspection_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            worker_id INTEGER NOT NULL,
            helmet_status TEXT NOT NULL,
            decision TEXT NOT NULL,
            checked_at TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (worker_id) REFERENCES workers(id)
        )
    """)

    # 현장 작업 보류 상태 테이블
    conn.execute("""
        CREATE TABLE IF NOT EXISTS site_control (
            id INTEGER PRIMARY KEY CHECK (id = 1),
            work_hold INTEGER NOT NULL DEFAULT 0,
            manager_ack INTEGER NOT NULL DEFAULT 0
        )
    """)

    # 시뮬레이션용 직원 A, B 등록
    conn.executemany(
        "INSERT OR IGNORE INTO workers (name) VALUES (?)",
        [("직원 A",), ("직원 B",)]
    )

    # 최초 작업 상태 생성
    conn.execute("""
        INSERT OR IGNORE INTO site_control
        (id, work_hold, manager_ack)
        VALUES (1, 0, 0)
    """)

    # 저장된 직원 확인
    workers = conn.execute(
        "SELECT id, name, helmet_status FROM workers"
    ).fetchall()


print("SQLite 데이터베이스 생성 완료!")

for worker in workers:
    print(
        f"직원 ID: {worker[0]} / "
        f"이름: {worker[1]} / "
        f"안전모: {worker[2]}"
    )
