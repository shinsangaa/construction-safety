
from typing import TypedDict
from uuid import uuid4

import streamlit as st
from langgraph.graph import StateGraph, START, END
from langgraph.types import Command, interrupt
from langgraph.checkpoint.memory import InMemorySaver


class SafetyState(TypedDict):
    helmet_a: bool | None
    helmet_b: bool | None
    status_a: str
    status_b: str
    work_hold: bool
    manager_ack: bool
    site_status: str


def label(value):
    if value is True:
        return "착용"
    if value is False:
        return "미착용"
    return "확인 불가"


def worker_a(state: SafetyState):
    return {"status_a": label(state["helmet_a"])}


def worker_b(state: SafetyState):
    return {"status_b": label(state["helmet_b"])}


def condition(state: SafetyState):
    if state["helmet_a"] is True and state["helmet_b"] is True:
        return "safe"
    return "unsafe"


def hold_work(state: SafetyState):
    return {
        "work_hold": True,
        "site_status": "작업 보류 - 관리자 확인 대기",
    }


def manager_review(state: SafetyState):
    answer = interrupt({
        "message": "관리소장에게 작업 보류 확인 요청"
    })
    return {
        "manager_ack": answer == "중지 확인",
        "site_status": "작업 보류 유지",
    }


def safe_record(state: SafetyState):
    status = (
        "기존 작업 보류 유지"
        if state["work_hold"]
        else "안전모 점검 통과 (작업 허가 아님)"
    )
    return {"site_status": status}


@st.cache_resource
def get_graph():
    builder = StateGraph(SafetyState)

    builder.add_node("worker_a", worker_a)
    builder.add_node("worker_b", worker_b)
    builder.add_node("hold_work", hold_work)
    builder.add_node("manager_review", manager_review)
    builder.add_node("safe_record", safe_record)

    builder.add_edge(START, "worker_a")
    builder.add_edge("worker_a", "worker_b")

    builder.add_conditional_edges(
        "worker_b",
        condition,
        {"safe": "safe_record", "unsafe": "hold_work"},
    )

    builder.add_edge("hold_work", "manager_review")
    builder.add_edge("manager_review", END)
    builder.add_edge("safe_record", END)

    return builder.compile(checkpointer=InMemorySaver())


def convert(value):
    return {
        "착용": True,
        "미착용": False,
        "확인 불가": None,
    }[value]


st.set_page_config(
    page_title="건설현장 안전관리",
    page_icon="👷",
    layout="wide",
)

st.title("👷 건설현장 안전관리 대시보드")
st.caption("로컬 테스트용 · 실제 작업중지 기능 없음")

if "work_hold" not in st.session_state:
    st.session_state.work_hold = False
    st.session_state.pending = False
    st.session_state.site_status = "미점검"

col1, col2 = st.columns(2)

with col1:
    helmet_a = st.selectbox(
        "직원 A 안전모 상태",
        ["착용", "미착용", "확인 불가"],
        index=1,
    )

with col2:
    helmet_b = st.selectbox(
        "직원 B 안전모 상태",
        ["착용", "미착용", "확인 불가"],
        index=0,
    )

graph = get_graph()

if st.button(
    "안전모 점검 실행",
    type="primary",
    disabled=st.session_state.pending,
):
    config = {
        "configurable": {"thread_id": uuid4().hex}
    }
    st.session_state.config = config

    result = graph.invoke(
        {
            "helmet_a": convert(helmet_a),
            "helmet_b": convert(helmet_b),
            "status_a": "미점검",
            "status_b": "미점검",
            "work_hold": st.session_state.work_hold,
            "manager_ack": False,
            "site_status": "점검 중",
        },
        config=config,
    )

    if "__interrupt__" in result:
        st.session_state.pending = True
        st.session_state.work_hold = True
        st.session_state.site_status = (
            "작업 보류 - 관리자 확인 대기"
        )
    else:
        st.session_state.site_status = result["site_status"]


if st.session_state.pending:
    st.warning("관리소장의 작업 보류 확인이 필요합니다.")

    if st.button("관리소장: 작업 보류 확인"):
        result = graph.invoke(
            Command(resume="중지 확인"),
            config=st.session_state.config,
        )
        st.session_state.pending = False
        st.session_state.site_status = result["site_status"]


st.divider()

st.subheader("현장 안전관리 결과")

if st.session_state.work_hold:
    st.error("작업 보류 상태입니다.")
else:
    st.info("현재 작업 보류 기록이 없습니다.")

st.write("**처리 상태:**", st.session_state.site_status)

st.caption(
    "본 화면은 시뮬레이터입니다. "
    "관리자 인증, 카메라 연결, 실제 작업중지 및 "
    "재개 승인은 아직 구현되지 않았습니다."
)
