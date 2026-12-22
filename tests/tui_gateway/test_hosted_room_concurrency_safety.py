"""Regression tests for hosted-room concurrency, worker cleanup, and route/room isolation."""

from __future__ import annotations

import threading
import time
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace

from gateway import hosted_room_driver as driver_state
from gateway import hosted_rooms
from tui_gateway.hosted_room_driver import HostedRoomBinding, HostedRoomRuntime
from tui_gateway.hosted_room_peer_transport import PeerMemberRoute
from tui_gateway.hosted_room_service import HostedRoomService


class _NoopRPC:
    def resolve_exact(self, *, profile, title, source):
        return None

    def create(self, *, profile, title, source):
        return {"session_id": f"{profile}-session", "title": title}

    def resume(self, *, profile, session_id, source):
        return {"session_id": session_id}

    def submit(self, *, profile, session_id, prompt, source, task, execution_generation, on_terminal, member_id):
        on_terminal({"status": "settled", "text": f"ok:{profile}"})
        return {"accepted": True}

    def history(self, *, profile, session_id, source):
        return []

    def info(self, *, profile, session_id, source):
        return {"active": False, "task_id": None}

    def interrupt(self, *, profile, session_id, source, expected_task_id):
        return {"interrupted": True}


class _NoopPeerClient:
    def __init__(self) -> None:
        self.revoked: list[str] = []

    def revoke_grant(self, *, grant: str):
        self.revoked.append(grant)
        return {"revoked": True}


def _make_server() -> SimpleNamespace:
    return SimpleNamespace(_methods={}, _sessions={}, _sessions_lock=threading.Lock())


def _create_room(db_path: Path, room_id: str, profile: str) -> HostedRoomBinding:
    gw_id = hosted_rooms.local_authority_gateway_id()
    hosted_rooms.create_room(
        db_path,
        room_id=room_id,
        name=f"Room {room_id}",
        members=[{"member_id": profile, "profile": profile, "handle": f"@{profile}", "target": {}}],
        authority_gateway_id=gw_id,
    )
    return HostedRoomBinding(room_id=room_id, gateway_id=gw_id, authority_epoch=1)


def _route(member_id: str, profile: str, grant: str) -> PeerMemberRoute:
    return PeerMemberRoute(
        home_install_id="home-1",
        member_id=member_id,
        target_install_id="peer-1",
        target_profile=profile,
        capability_digest="cap-1",
        execution_policy_digest="pol-1",
        cancellation_scope_id=f"cancel-{member_id}",
        trace_id=f"trace-{member_id}",
        grant=grant,
    )


def test_runtime_shared_state_survives_concurrent_room_contention(tmp_path: Path) -> None:
    """Concurrent lease/recovery/retry/ambiguous mutations must not raise or drop entries."""
    db_path = tmp_path / "state.db"
    bindings = [_create_room(db_path, f"room-{i}", f"prof-{i}") for i in range(4)]
    runtime = HostedRoomRuntime(
        db_path=db_path,
        rooms=bindings,
        turn_lock=lambda _p: nullcontext(),
        rpc=_NoopRPC(),
        max_concurrent_rooms=4,
    )

    errors: list[BaseException] = []
    stop = threading.Event()

    def hammer_room(binding: HostedRoomBinding) -> None:
        try:
            task = {
                "identity": driver_state.TaskIdentity(binding.room_id, f"task-{binding.room_id}", "t1", "turn1"),
                "payload": {"target_profile": binding.room_id, "target_member_id": binding.room_id},
            }
            for i in range(40):
                if stop.is_set():
                    return
                lease = runtime._ensure_lease(binding)
                with runtime._status_lock:
                    runtime._recovered_leases.add((lease.room_id, lease.lease_generation))
                    runtime._ambiguous_rooms[binding.room_id] = float(i)
                    runtime._inspected_indeterminate_attempts.add((binding.room_id, f"task-{i}", 1))
                runtime._defer_unavailable_route(task)
                with runtime._status_lock:
                    runtime._ambiguous_rooms.pop(binding.room_id, None)
                    runtime._inspected_indeterminate_attempts.discard((binding.room_id, f"task-{i}", 1))
        except BaseException as exc:
            errors.append(exc)
            stop.set()

    def hammer_release() -> None:
        try:
            for _ in range(40):
                if stop.is_set():
                    return
                runtime._release_idle_leases()
        except BaseException as exc:
            errors.append(exc)
            stop.set()

    threads = [threading.Thread(target=hammer_room, args=(b,)) for b in bindings]
    threads.append(threading.Thread(target=hammer_release))
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=10.0)
        assert not t.is_alive()

    assert errors == []


def test_dead_room_worker_is_reaped_and_independent_rooms_progress(tmp_path: Path) -> None:
    """A stalled room worker must not block another room, and dead thread slots are reaped."""
    db_path = tmp_path / "state.db"
    b1 = _create_room(db_path, "room-slow", "alpha")
    b2 = _create_room(db_path, "room-fast", "beta")

    release_slow = threading.Event()
    slow_started = threading.Event()
    fast_finished = threading.Event()

    def prepare(binding: HostedRoomBinding) -> None:
        if binding.room_id == "room-slow":
            slow_started.set()
            release_slow.wait(timeout=5.0)
        else:
            fast_finished.set()

    runtime = HostedRoomRuntime(
        db_path=db_path,
        rooms=(b1, b2),
        turn_lock=lambda _p: nullcontext(),
        rpc=_NoopRPC(),
        prepare_room=prepare,
        max_concurrent_rooms=2,
        poll_interval_seconds=0.05,
        active_poll_interval_seconds=0.05,
    )
    runtime.start()
    try:
        assert slow_started.wait(timeout=3.0)
        assert fast_finished.wait(timeout=3.0)
    finally:
        release_slow.set()
        assert runtime.stop(timeout=5.0)

    # Dead threads injected into _room_threads must be reaped cleanly on the next cycle.
    dead = threading.Thread(target=lambda: None)
    dead.start()
    dead.join()
    with runtime._status_lock:
        runtime._room_threads["stale-room"] = dead
        runtime._thread = threading.current_thread()
    runtime._run_cycle()
    with runtime._status_lock:
        assert "stale-room" not in runtime._room_threads
        runtime._thread = None


def test_service_peer_route_publish_resolve_and_revoke_are_atomic_and_isolated(tmp_path: Path) -> None:
    """Concurrent publish/resolve/revoke never expose a route without its client or leak across rooms."""
    db_path = tmp_path / "state.db"
    b_a = _create_room(db_path, "room-a", "prof-a")
    _create_room(db_path, "room-b", "prof-b")
    service = HostedRoomService(_make_server(), db_path=db_path)

    client_a = _NoopPeerClient()
    client_b = _NoopPeerClient()
    route_a = _route("prof-a", "prof-a", "grant-a")
    route_b = _route("prof-b", "prof-b", "grant-b")
    service._publish_route(("room-a", "prof-a"), route_a, client_a)
    service._publish_route(("room-b", "prof-b"), route_b, client_b)
    service._set_pending_action("room-a", "prof-a", {"kind": "approval", "request_id": "req-a"})

    # Room B status must never see Room A's pending actions or routes.
    status_b = service.status("room-b")
    assert status_b["pending_actions"] == []
    assert [r["room_id"] for r in status_b["peer_routes"]] == ["room-b"]

    errors: list[BaseException] = []
    done = threading.Event()

    def resolver() -> None:
        task = {"payload": {"target_member_id": "prof-a", "target_profile": "prof-a", "source_event_seq": 1}}
        try:
            while not done.is_set():
                try:
                    service._resolve_member_transport(b_a, task)
                except RuntimeError as exc:
                    if "client is unavailable" in str(exc):
                        errors.append(exc)
                time.sleep(0.001)
        except BaseException as exc:
            errors.append(exc)

    def mutator() -> None:
        try:
            for _ in range(10):
                service._publish_route(("room-a", "prof-a"), route_a, client_a)
                service.revoke_room_routes("room-a")
        except BaseException as exc:
            errors.append(exc)
        finally:
            done.set()

    t_res = threading.Thread(target=resolver)
    t_mut = threading.Thread(target=mutator)
    t_res.start()
    t_mut.start()
    try:
        t_mut.join(timeout=15.0)
        done.set()
        t_res.join(timeout=15.0)
    finally:
        done.set()
    assert not t_mut.is_alive() and not t_res.is_alive()
    assert errors == []

    # Room B's route remained completely isolated and intact.
    assert service._route_statuses("room-b") == [
        {"room_id": "room-b", "member_id": "prof-b", "status": "ready"}
    ]
    assert ("room-b", "prof-b") in service.peer_routes
    assert client_b.revoked == []
