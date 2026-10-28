
from typing import TypedDict

from langgraph.graph import StateGraph, START, END
from langgraph.types import interrupt, Command
from langgraph.checkpoint.memory import InMemorySaver


# 1. 그래프 상태
class SafetyState(TypedDict):
    observations: list[dict[str, bool | None]]
    cycle: int
    helmet_a: bool | None
    helmet_b: bool | None
    work_hold: bool
    manager_ack: bool


# 2. 가상 센서 데이터 읽기
def read_helmets(state: SafetyState):
    data = state["observations"][state["cycle"]]
    print(f"\n--- {state['cycle'] + 1}차 점검 ---")
    return {
        "helmet_a": data["A"],
        "helmet_b": data["B"],
    }


def label(value):
    if value is True:
        return "착용"
    if value is False:
        return "미착용"
    return "확인 불가"


# 3. 직원별 점검 노드
def worker_a(state: SafetyState):
    print("직원 A:", label(state["helmet_a"]))
    return {}


def worker_b(state: SafetyState):
    print("직원 B:", label(state["helmet_b"]))
    return {}


# 4. 조건분기
def safety_condition(state: SafetyState):
    if state["helmet_a"] is True and state["helmet_b"] is True:
        return "safe"
    return "unsafe"


# 5. 위험 감지 시 즉시 작업 보류 상태 기록
def hold_work(state: SafetyState):
    print("경고! 작업 보류 상태로 전환합니다.")
    return {"work_hold": True}


# 6. 관리소장 확인 Interrupt
def manager_review(state: SafetyState):
    answer = interrupt({
        "message": "관리소장의 작업 보류 확인이 필요합니다.",
        "action": "중지",
    })

    print("관리소장 작업 보류 확인:", answer)
    return {"manager_ack": answer == "중지"}


# 7. 안전모 착용 점검 정상
def safe_record(state: SafetyState):
    print("안전모 착용 점검 이상 없음")
    return {}


# 8. 다음 점검으로 이동
def next_cycle(state: SafetyState):
    print(
        "현재 작업 상태:",
        "보류" if state["work_hold"] else "점검 중"
    )
    return {"cycle": state["cycle"] + 1}


def continue_check(state: SafetyState):
    if state["cycle"] < len(state["observations"]):
        return "again"
    return "done"


# 9. 그래프 구성
builder = StateGraph(SafetyState)

builder.add_node("read_helmets", read_helmets)
builder.add_node("worker_a", worker_a)
builder.add_node("worker_b", worker_b)
builder.add_node("hold_work", hold_work)
builder.add_node("manager_review", manager_review)
builder.add_node("safe_record", safe_record)
builder.add_node("next_cycle", next_cycle)

builder.add_edge(START, "read_helmets")
builder.add_edge("read_helmets", "worker_a")
builder.add_edge("worker_a", "worker_b")

builder.add_conditional_edges(
    "worker_b",
    safety_condition,
    {
        "safe": "safe_record",
        "unsafe": "hold_work",
    },
)

builder.add_edge("hold_work", "manager_review")
builder.add_edge("manager_review", "next_cycle")
builder.add_edge("safe_record", "next_cycle")

builder.add_conditional_edges(
    "next_cycle",
    continue_check,
    {"again": "read_helmets", "done": END},
)

app = builder.compile(checkpointer=InMemorySaver())


# 10. 테스트 시나리오
initial_state: SafetyState = {
    "observations": [
        {"A": False, "B": True},
        {"A": True, "B": True},
    ],
    "cycle": 0,
    "helmet_a": None,
    "helmet_b": None,
    "work_hold": False,
    "manager_ack": False,
}

config = {"configurable": {"thread_id": "safety-demo-1"}}

result = app.invoke(initial_state, config=config)

# 11. 관리자 입력 대기 및 실행 재개
while "__interrupt__" in result:
    print("\n관리소장 확인이 필요합니다.")

    answer = input(
        "작업 보류를 확인하려면 '중지' 입력: "
    ).strip()

    if answer != "중지":
        print("관리자 확인이 없어 실행을 종료합니다.")
        break

    result = app.invoke(
        Command(resume=answer),
        config=config,
    )

if "__interrupt__" not in result:
    print("\n=== 최종 결과 ===")
    print("점검 완료 횟수:", result["cycle"])
    print("관리자 확인:", result["manager_ack"])
    print(
        "작업 상태:",
        "보류 유지" if result["work_hold"] else "점검 중",
    )
