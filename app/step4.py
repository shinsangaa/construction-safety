
import argparse
from pathlib import Path
from typing import TypedDict

from langgraph.graph import StateGraph, START, END
from langgraph.types import interrupt, Command
from langgraph.checkpoint.sqlite import SqliteSaver


DB = Path("/app/data/local/langgraph_checkpoints.db")


class SafetyState(TypedDict):
    helmets: dict[str, bool | None]
    work_hold: bool
    manager_ack: bool
    status: str


def check_helmets(state: SafetyState):
    print("\n안전모 점검 결과")

    for name, value in state["helmets"].items():
        label = (
            "착용" if value is True
            else "미착용" if value is False
            else "확인 불가"
        )
        print(f"{name}: {label}")

    return {}


def condition(state: SafetyState):
    if all(v is True for v in state["helmets"].values()):
        return "safe"
    return "unsafe"


def safe_node(state: SafetyState):
    return {
        "status": "안전모 점검 통과 (작업 허가 아님)"
    }


def hold_node(state: SafetyState):
    print("작업 보류 요청 발생")
    return {
        "work_hold": True,
        "status": "관리소장 확인 대기",
    }


def manager_review(state: SafetyState):
    answer = interrupt({
        "message": "관리소장 작업 보류 확인 필요",
        "action": "중지 확인",
    })

    return {
        "manager_ack": answer == "중지 확인",
        "status": "작업 보류 유지",
    }


def build_graph(checkpointer):
    builder = StateGraph(SafetyState)

    builder.add_node("check", check_helmets)
    builder.add_node("safe", safe_node)
    builder.add_node("hold", hold_node)
    builder.add_node("manager_review", manager_review)

    builder.add_edge(START, "check")

    builder.add_conditional_edges(
        "check",
        condition,
        {"safe": "safe", "unsafe": "hold"},
    )

    builder.add_edge("safe", END)
    builder.add_edge("hold", "manager_review")
    builder.add_edge("manager_review", END)

    return builder.compile(checkpointer=checkpointer)


def show_status(graph, config):
    snapshot = graph.get_state(config)

    if snapshot is None or not snapshot.values:
        print("아직 저장된 점검 실행이 없습니다.")
        return

    print("저장된 작업 상태:", snapshot.values["status"])
    print("작업 보류:", snapshot.values["work_hold"])
    print("관리자 확인:", snapshot.values["manager_ack"])
    print("재개 대기:", bool(snapshot.next))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "command",
        choices=["start", "status", "resume"],
    )
    parser.add_argument(
        "--thread",
        default="safety-demo-001",
    )
    args = parser.parse_args()

    config = {
        "configurable": {"thread_id": args.thread}
    }

    with SqliteSaver.from_conn_string(str(DB)) as saver:
        graph = build_graph(saver)
        snapshot = graph.get_state(config)

        if args.command == "start":
            if snapshot is not None and snapshot.values:
                print("이미 저장된 실행입니다.")
                show_status(graph, config)
                return

            result = graph.invoke(
                {
                    "helmets": {
                        "직원 A": False,
                        "직원 B": True,
                    },
                    "work_hold": False,
                    "manager_ack": False,
                    "status": "점검 전",
                },
                config=config,
            )

            if "__interrupt__" in result:
                print("관리소장 확인 대기 상태가 저장되었습니다.")

        elif args.command == "status":
            show_status(graph, config)

        elif args.command == "resume":
            if snapshot is None or not snapshot.next:
                print("재개할 중단 작업이 없습니다.")
                return

            answer = input(
                "'중지 확인'을 입력하세요: "
            ).strip()

            if answer != "중지 확인":
                print("확인되지 않아 중단 상태를 유지합니다.")
                return

            result = graph.invoke(
                Command(resume=answer),
                config=config,
            )

            print("관리소장 확인 처리 완료")
            print("최종 상태:", result["status"])
            show_status(graph, config)


if __name__ == "__main__":
    main()
