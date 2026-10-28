
import sqlite3
from contextlib import closing
from pathlib import Path
from typing import TypedDict

import streamlit as st
from langgraph.graph import StateGraph, START, END


# 1. 데이터베이스 경로
DB_PATH = Path("/app/data/local/safety.db")
OPTIONS = ["착용", "미착용", "확인 불가"]


# 2. SQLite 조회 및 수정 함수
def fetch(sql, params=()):
    with closing(sqlite3.connect(DB_PATH)) as conn:
        return conn.execute(sql, params).fetchall()


def execute(sql, params=()):
    with closing(sqlite3.connect(DB_PATH)) as conn:
        with conn:
            conn.execute(sql, params)


# 3. LangGraph 상태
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
    return {"decision": "안전모 점검 이상 없음"}


@st.cache_resource
def create_graph():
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


# 4. 점검 결과를 SQLite에 저장
def save_inspection(workers, needs_hold):
    with closing(sqlite3.connect(DB_PATH)) as conn:
        with conn:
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

            if needs_hold:
                conn.execute(
                    """
                    UPDATE site_control
                    SET work_hold = 1, manager_ack = 0
                    WHERE id = 1
                    """
                )


# 5. Streamlit 화면
st.set_page_config(
    page_title="건설현장 안전관리 V2",
    page_icon="👷",
    layout="wide",
)

st.title("👷 건설현장 안전관리 V2")
st.caption("SQLite + LangGraph · 로컬 테스트")

if not DB_PATH.exists():
    st.error("safety.db 파일이 없습니다. DB 초기화를 먼저 실행하세요.")
    st.stop()


# 6. 직원 등록
st.subheader("직원 등록")

with st.form("add_worker"):
    new_name = st.text_input(
        "새 직원 이름 또는 ID",
        max_chars=50,
        placeholder="예: 직원 C",
    )
    submitted = st.form_submit_button("직원 추가")

if submitted:
    name = new_name.strip()

    if not name:
        st.warning("직원 이름을 입력하세요.")
    else:
        try:
            execute(
                "INSERT INTO workers (name) VALUES (?)",
                (name,),
            )
            st.rerun()
        except sqlite3.IntegrityError:
            st.error("이미 등록된 직원 이름입니다.")


# 7. 직원 목록
st.divider()
st.subheader("직원별 안전모 상태")

workers = fetch(
    """
    SELECT id, name, helmet_status
    FROM workers
    WHERE active = 1
    ORDER BY id
    """
)

for worker_id, name, status in workers:
    c1, c2, c3, c4 = st.columns([3, 3, 1, 1])

    with c1:
        st.write(f"**{name}** (ID: {worker_id})")

    with c2:
        selected = st.selectbox(
            "안전모 상태",
            OPTIONS,
            index=OPTIONS.index(status),
            key=f"helmet_{worker_id}",
            label_visibility="collapsed",
        )

    with c3:
        if st.button("저장", key=f"save_{worker_id}"):
            execute(
                """
                UPDATE workers
                SET helmet_status = ?
                WHERE id = ?
                """,
                (selected, worker_id),
            )
            st.rerun()

    with c4:
        if st.button("제외", key=f"remove_{worker_id}"):
            execute(
                "UPDATE workers SET active = 0 WHERE id = ?",
                (worker_id,),
            )
            st.rerun()


# 8. 전체 직원 점검
st.divider()
st.subheader("전체 직원 안전모 점검")

if st.button(
    "전체 안전모 점검 실행",
    type="primary",
    disabled=not bool(workers),
):
    workers = fetch(
        """
        SELECT id, name, helmet_status
        FROM workers
        WHERE active = 1
        ORDER BY id
        """
    )

    result = create_graph().invoke({
        "statuses": [w[2] for w in workers],
        "needs_hold": False,
        "decision": "",
    })

    save_inspection(
        workers,
        result["needs_hold"],
    )

    st.session_state.last_decision = result["decision"]
    st.rerun()


if "last_decision" in st.session_state:
    st.info(st.session_state.last_decision)


# 9. 작업 보류 상태 조회
control = fetch(
    """
    SELECT work_hold, manager_ack
    FROM site_control
    WHERE id = 1
    """
)[0]

work_hold, manager_ack = control

if work_hold:
    st.error("작업 보류 상태입니다.")

    if not manager_ack:
        st.warning("관리소장 확인 대기 중입니다.")

        if st.button("관리소장: 작업 보류 확인"):
            execute(
                """
                UPDATE site_control
                SET manager_ack = 1
                WHERE id = 1
                """
            )
            st.rerun()
    else:
        st.info("관리소장이 작업 보류를 확인했습니다.")
else:
    st.info("현재 작업 보류 기록 없음 (작업 허가 아님)")


# 10. 점검 이력 조회
st.divider()
st.subheader("최근 안전모 점검 기록")

logs = fetch(
    """
    SELECT w.name, l.helmet_status,
           l.decision, l.checked_at
    FROM inspection_logs AS l
    JOIN workers AS w ON l.worker_id = w.id
    ORDER BY l.id DESC
    LIMIT 20
    """
)

if logs:
    st.table([
        {
            "직원": name,
            "안전모": status,
            "판단": decision,
            "점검시각(UTC)": checked_at,
        }
        for name, status, decision, checked_at in logs
    ])
else:
    st.write("아직 저장된 점검 기록이 없습니다.")

st.caption(
    "이 화면은 관리자 인증 및 실제 작업중지 기능이 "
    "없는 시뮬레이터입니다. 작업 보류 해제 기능은 "
    "별도 검증 후 구현합니다."
)
