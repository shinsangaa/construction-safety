
import sqlite3
from pathlib import Path
from typing import TypedDict

import streamlit as st
from langgraph.graph import StateGraph, START, END


DB_PATH = Path("/app/data/local/safety.db")
OPTIONS = ["착용", "미착용", "확인 불가"]


# 1. 데이터베이스 함수
def query(sql, params=()):
    with sqlite3.connect(DB_PATH, timeout=10) as conn:
        return conn.execute(sql, params).fetchall()


def execute(sql, params=()):
    with sqlite3.connect(DB_PATH, timeout=10) as conn:
        conn.execute(sql, params)


# 2. LangGraph 상태 클래스
class SafetyState(TypedDict):
    statuses: list[str]
    needs_hold: bool
    decision: str


def classify(state: SafetyState):
    unsafe = any(
        status != "착용"
        for status in state["statuses"]
    )
    return {"needs_hold": unsafe}


def route(state: SafetyState):
    return "hold" if state["needs_hold"] else "ok"


def hold_node(state: SafetyState):
    return {"decision": "작업 보류 요청"}


def safe_node(state: SafetyState):
    return {
        "decision": "안전모 점검 이상 없음 (작업 허가 아님)"
    }


@st.cache_resource
def make_graph():
    builder = StateGraph(SafetyState)

    builder.add_node("classify", classify)
    builder.add_node("hold", hold_node)
    builder.add_node("safe", safe_node)

    builder.add_edge(START, "classify")

    builder.add_conditional_edges(
        "classify",
        route,
        {"hold": "hold", "ok": "safe"},
    )

    builder.add_edge("hold", END)
    builder.add_edge("safe", END)

    return builder.compile()


# 3. 점검 결과 및 작업 보류 이력 저장
def inspect_workers(workers):
    result = make_graph().invoke({
        "statuses": [w[2] for w in workers],
        "needs_hold": False,
        "decision": "",
    })

    with sqlite3.connect(DB_PATH, timeout=10) as conn:
        for worker_id, name, status in workers:
            decision = (
                "착용 확인 (작업 허가 아님)"
                if status == "착용"
                else "작업 보류 요청"
            )

            conn.execute(
                """
                INSERT INTO inspection_logs
                (worker_id, helmet_status, decision)
                VALUES (?, ?, ?)
                """,
                (worker_id, status, decision),
            )

        if result["needs_hold"]:
            conn.execute(
                """
                UPDATE site_control
                SET work_hold = 1, manager_ack = 0
                WHERE id = 1
                """
            )

            conn.execute(
                """
                INSERT INTO manager_actions (action, actor)
                VALUES (?, ?)
                """,
                (
                    "작업 보류 요청 발생",
                    "자동 점검 시뮬레이터",
                ),
            )

    return result["decision"]


# 4. 관리소장 확인 이력 저장
def acknowledge_hold():
    with sqlite3.connect(DB_PATH, timeout=10) as conn:
        cursor = conn.execute(
            """
            UPDATE site_control
            SET manager_ack = 1
            WHERE id = 1
              AND work_hold = 1
              AND manager_ack = 0
            """
        )

        if cursor.rowcount:
            conn.execute(
                """
                INSERT INTO manager_actions (action, actor)
                VALUES (?, ?)
                """,
                (
                    "작업 보류 확인",
                    "미인증 테스트 UI",
                ),
            )


# 5. Streamlit 화면
st.set_page_config(
    page_title="건설현장 안전관리 V3",
    page_icon="👷",
    layout="wide",
)

st.title("👷 건설현장 안전관리 V3")
st.caption(
    "로컬 시뮬레이터 | DB는 UTC 저장, "
    "화면은 한국시간(KST) 표시"
)


if not DB_PATH.exists():
    st.error("safety.db 파일이 없습니다.")
    st.stop()


# 관리자 활동 기록 테이블 자동 생성
execute("""
    CREATE TABLE IF NOT EXISTS manager_actions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        action TEXT NOT NULL,
        actor TEXT NOT NULL,
        occurred_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    )
""")


# 6. 직원 추가
st.subheader("직원 추가")

with st.form("add_worker", clear_on_submit=True):
    name = st.text_input(
        "직원 이름",
        placeholder="예: 직원 D",
        max_chars=50,
    )

    add = st.form_submit_button("직원 등록")

if add:
    if not name.strip():
        st.warning("직원 이름을 입력하세요.")
    else:
        try:
            execute(
                "INSERT INTO workers (name) VALUES (?)",
                (name.strip(),),
            )
            st.rerun()
        except sqlite3.IntegrityError:
            st.error("이미 등록된 이름입니다.")


# 7. 직원별 안전모 상태 입력
workers = query("""
    SELECT id, name, helmet_status
    FROM workers
    WHERE active = 1
    ORDER BY id
""")

st.subheader("직원별 안전모 수동 입력")

if workers:
    selections = {}

    with st.form("status_form"):
        for worker_id, name, status in workers:
            selections[worker_id] = st.selectbox(
                f"{name} (ID: {worker_id})",
                OPTIONS,
                index=(
                    OPTIONS.index(status)
                    if status in OPTIONS else 2
                ),
                key=f"status_{worker_id}",
            )

        save = st.form_submit_button(
            "모든 직원 상태 저장"
        )

    if save:
        with sqlite3.connect(DB_PATH, timeout=10) as conn:
            conn.executemany(
                """
                UPDATE workers
                SET helmet_status = ?
                WHERE id = ?
                """,
                [
                    (status, worker_id)
                    for worker_id, status in selections.items()
                ],
            )
        st.rerun()

    excluded = st.selectbox(
        "점검 대상에서 제외할 직원",
        [w[0] for w in workers],
        format_func=lambda wid: next(
            name for i, name, _ in workers if i == wid
        ),
    )

    if st.button("선택 직원 비활성화 (삭제 아님)"):
        execute(
            "UPDATE workers SET active = 0 WHERE id = ?",
            (excluded,),
        )
        st.rerun()
else:
    st.info("등록된 활성 직원이 없습니다.")


# 8. 전체 직원 점검
st.divider()
st.subheader("전체 직원 안전모 점검")

if st.button(
    "전체 안전모 점검 실행",
    type="primary",
    disabled=not bool(workers),
):
    workers = query("""
        SELECT id, name, helmet_status
        FROM workers
        WHERE active = 1
        ORDER BY id
    """)

    st.session_state["last_decision"] = (
        inspect_workers(workers)
    )

    st.rerun()


if "last_decision" in st.session_state:
    st.info(st.session_state["last_decision"])


# 9. 관리자 확인 및 작업 보류
work_hold, manager_ack = query("""
    SELECT work_hold, manager_ack
    FROM site_control
    WHERE id = 1
""")[0]

if work_hold:
    st.error("작업 보류 유지 (시뮬레이션)")

    if manager_ack:
        st.info(
            "작업 보류 확인 완료. "
            "보류 해제는 구현되지 않았습니다."
        )
    else:
        st.warning("관리소장 확인 대기 중")

        if st.button(
            "관리소장: 보류 확인 (시연용, 해제 아님)"
        ):
            acknowledge_hold()
            st.rerun()
else:
    st.info(
        "작업 보류 기록 없음 (작업 허가 아님)"
    )


# 10. 점검 이력 - UTC를 KST로 변환
st.divider()
st.subheader("최근 점검 기록 — 한국시간(KST)")

logs = query("""
    SELECT
        w.name,
        l.helmet_status,
        l.decision,
        datetime(l.checked_at, '+9 hours')
    FROM inspection_logs AS l
    JOIN workers AS w ON w.id = l.worker_id
    ORDER BY l.id DESC
    LIMIT 20
""")

st.dataframe(
    [
        {
            "직원": name,
            "안전모": status,
            "판단": decision,
            "점검시각(KST)": checked_at,
        }
        for name, status, decision, checked_at in logs
    ],
    width="stretch",
    hide_index=True,
)


# 11. 관리소장 확인 이력
st.subheader("관리소장 보류 확인 이력 — 한국시간(KST)")

actions = query("""
    SELECT
        action,
        actor,
        datetime(occurred_at, '+9 hours')
    FROM manager_actions
    ORDER BY id DESC
    LIMIT 20
""")

st.dataframe(
    [
        {
            "행동": action,
            "기록 주체": actor,
            "기록시각(KST)": occurred_at,
        }
        for action, actor, occurred_at in actions
    ],
    width="stretch",
    hide_index=True,
)


st.caption(
    "안전모 상태는 수동 입력입니다. "
    "관리자 인증 및 실제 작업중지·재개 기능은 없습니다. "
    "확인 기록은 법적 승인이나 작업 허가를 의미하지 않습니다."
)
