import pytest

from agent.tool_registry import (
    DuplicateToolError,
    ToolDescriptor,
    ToolNotRegisteredError,
    ToolOperationClass,
    ToolRegistrationError,
    ToolRegistry,
)


class ExampleTool:
    def __init__(self) -> None:
        self.calls = 0

    def validate_input(self, input_document: object) -> None:
        if not isinstance(input_document, dict):
            raise ValueError("input must be an object")

    def execute(self, input_document: object) -> object:
        self.calls += 1
        return {"accepted": True}


def _descriptor(
    *,
    tool_id: str = "core.example.echo",
    version: int = 1,
    required_permissions: tuple[str, ...] = ("tool.example.echo",),
    operation_class: ToolOperationClass = ToolOperationClass.RESTRICTED,
) -> ToolDescriptor:
    return ToolDescriptor(
        tool_id=tool_id,
        version=version,
        description="Example core Tool",
        required_permissions=required_permissions,
        operation_class=operation_class,
    )


def test_registry_registers_and_resolves_exact_version_metadata() -> None:
    registry = ToolRegistry()
    handler = ExampleTool()
    descriptor = _descriptor()

    registry.register(descriptor, handler)

    assert registry.resolve("core.example.echo", 1) is descriptor
    assert registry.list_tools() == (descriptor,)
    assert handler.calls == 0


def test_registry_lists_tools_in_deterministic_order_and_returns_immutable_snapshot() -> None:
    registry = ToolRegistry()
    first = _descriptor(tool_id="core.zeta.read")
    second = _descriptor(tool_id="core.alpha.read")

    registry.register(first, ExampleTool())
    registry.register(second, ExampleTool())

    snapshot = registry.list_tools()

    assert snapshot == (second, first)
    assert isinstance(snapshot, tuple)


def test_registry_rejects_duplicate_tool_id_and_version() -> None:
    registry = ToolRegistry()
    descriptor = _descriptor()
    registry.register(descriptor, ExampleTool())

    with pytest.raises(DuplicateToolError):
        registry.register(descriptor, ExampleTool())


@pytest.mark.parametrize(
    ("descriptor", "message"),
    [
        (_descriptor(tool_id="plugin.example.echo"), "core"),
        (_descriptor(tool_id="Core.example.echo"), "core"),
        (_descriptor(version=0), "positive integer"),
        (_descriptor(version=True), "positive integer"),
        (_descriptor(required_permissions=()), "required permissions"),
        (_descriptor(required_permissions=("bad permission",)), "valid identifiers"),
        (
            _descriptor(required_permissions=("tool.example.echo", "tool.example.echo")),
            "unique",
        ),
        (
            _descriptor(operation_class=ToolOperationClass.PROHIBITED),
            "prohibited",
        ),
    ],
)
def test_registry_rejects_invalid_tool_declarations(
    descriptor: ToolDescriptor, message: str
) -> None:
    with pytest.raises(ToolRegistrationError, match=message):
        ToolRegistry().register(descriptor, ExampleTool())


def test_registry_rejects_handler_without_contract() -> None:
    class InvalidHandler:
        def execute(self, input_document: object) -> object:
            return input_document

    with pytest.raises(ToolRegistrationError, match="validate_input and execute"):
        ToolRegistry().register(_descriptor(), InvalidHandler())


def test_registry_fails_closed_for_unknown_id_or_version() -> None:
    registry = ToolRegistry()
    registry.register(_descriptor(), ExampleTool())

    with pytest.raises(ToolNotRegisteredError):
        registry.resolve("core.example.echo", 2)

    with pytest.raises(ToolNotRegisteredError):
        registry.resolve("core.example.missing", 1)


def test_registry_rejects_invalid_lookup_arguments() -> None:
    registry = ToolRegistry()

    with pytest.raises(ToolRegistrationError):
        registry.resolve("plugin.example.echo", 1)

    with pytest.raises(ToolRegistrationError):
        registry.resolve("core.example.echo", True)


def test_permission_declarations_do_not_execute_or_grant_tool_access() -> None:
    registry = ToolRegistry()
    handler = ExampleTool()
    descriptor = _descriptor(
        required_permissions=("filesystem.read.workspace", "tool.example.echo")
    )

    registry.register(descriptor, handler)
    resolved = registry.resolve(descriptor.tool_id, descriptor.version)

    assert resolved.required_permissions == (
        "filesystem.read.workspace",
        "tool.example.echo",
    )
    assert handler.calls == 0
    assert not hasattr(registry, "invoke")
