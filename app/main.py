
from typing import TypedDict
from langgraph.graph import StateGraph, START, END


# 1. 안전관리 상태 저장
class SafetyState(TypedDict):
    helmet_a: bool | None
    helmet_b: bool | None
    status_a: str
    status_b: str
    site_status: str


# 2. 안전모 상태를 표시하는 함수
def helmet_label(value):
    if value is True:
        return "착용"
    if value is False:
        return "미착용"
    return "확인 불가"


# 3. 직원 A 점검 노드
def worker_a(state: SafetyState):
    result = helmet_label(state["helmet_a"])
    print(f"직원 A: {result}")
    return {"status_a": result}


# 4. 직원 B 점검 노드
def worker_b(state: SafetyState):
    result = helmet_label(state["helmet_b"])
    print(f"직원 B: {result}")
    return {"status_b": result}


# 5. 조건분기
def safety_condition(state: SafetyState):
    if state["helmet_a"] is True and state["helmet_b"] is True:
        return "safe"
    return "stop"


# 6. 관리소장 작업 보류 처리
def manager_stop(state: SafetyState):
    print("경고: 안전모 미착용 또는 확인 불가!")
    print("관리소장에게 확인 요청")
    return {"site_status": "작업 보류"}


# 7. 정상 점검 결과 기록
def safe_record(state: SafetyState):
    print("안전모 착용 점검 이상 없음")
    return {"site_status": "점검 이상 없음"}


# 8. LangGraph 구성
graph = StateGraph(SafetyState)

graph.add_node("worker_a", worker_a)
graph.add_node("worker_b", worker_b)
graph.add_node("manager_stop", manager_stop)
graph.add_node("safe_record", safe_record)

graph.add_edge(START, "worker_a")
graph.add_edge("worker_a", "worker_b")

graph.add_conditional_edges(
    "worker_b",
    safety_condition,
    {
        "safe": "safe_record",
        "stop": "manager_stop",
    },
)

graph.add_edge("manager_stop", END)
graph.add_edge("safe_record", END)

app = graph.compile()


# 9. 테스트 데이터
initial_state: SafetyState = {
    "helmet_a": False,
    "helmet_b": True,
    "status_a": "미점검",
    "status_b": "미점검",
    "site_status": "미점검",
}

result = app.invoke(initial_state)

print("최종 점검 결과:", result["site_status"])
