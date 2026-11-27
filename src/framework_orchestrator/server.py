"""MCP registration layer. Registers tools, prompts and resources and delegates to core/."""

import logging
from collections.abc import Callable
from typing import Any, Literal

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ResourceError, ResourceNotFoundError
from mcp.server.mcpserver.prompts import Prompt
from mcp.server.mcpserver.prompts.base import PromptArgument

from framework_orchestrator import __version__
from framework_orchestrator.config import DATA_DIRS, PROMPTS_DIR, TEMPLATES_DIR
from framework_orchestrator.core import (
    detector,
    generator,
    planner,
    prompt_loader,
    registry,
    resources,
    scaffolder,
    validator,
    writer,
)
from framework_orchestrator.core import locators as locator_agent
from framework_orchestrator.core.errors import ToolError
from framework_orchestrator.core.models import ClassRequest, LocatorRequest, PromptSpec
from framework_orchestrator.logging_setup import configure_logging

SERVER_NAME = "framework-orchestrator"

logger = logging.getLogger(__name__)

mcp = MCPServer(name=SERVER_NAME, version=__version__)
manifests = planner.ManifestStore()


@mcp.tool()
def ping() -> dict[str, Any]:
    """Health check: confirm the framework-orchestrator server is running.

    Call when: verifying the server is connected or checking its version.
    Do NOT call when: doing real work; it inspects or changes nothing.
    Args: none.
    Returns: status ("ok") and version (server package version).
    Next: detect_project.
    """
    return {"status": "ok", "version": __version__}


@mcp.tool()
def detect_project(root: str = ".") -> dict[str, Any]:
    """Inspect a workspace and report its QA automation stack and existing classes. Read-only.

    Call when: starting any framework or class request, before list_templates or planning.
    Do NOT call when: you already called it in this task and no files changed since.
    Args: root: absolute path of the user's workspace folder (pass it explicitly; "." is the
        server's own working directory, not necessarily the user's project).
    Returns: status; language; build_tool; test_tool; runner; pattern; base_package;
        matched_pack (template pack name or null); existing_classes [{name, kind, path}];
        conventions_resource (read it before generating code, or null); is_empty.
        On failure: {"status":"error","errors":[{file,line,message,code}]} with code
        ROOT_NOT_FOUND or INVALID_BUILD_FILE.
    Next: list_templates when matched_pack is null, otherwise plan_framework or generate_class.
    """
    return detector.detect_project(root, TEMPLATES_DIR).model_dump(mode="json")


@mcp.tool()
def list_templates() -> dict[str, Any]:
    """List the available template packs (one per tool + language + runner + pattern stack).

    Call when: choosing a stack for a new framework, or detect_project returned matched_pack null.
    Do NOT call when: detect_project already matched a pack and the user did not ask to switch.
    Args: none.
    Returns: status ("ok", or "partial" if some packs are invalid); packs [{name, display_name,
        language, test_tool, runner, pattern, build_tool, kinds, variables [{name, default,
        required}]}]; errors (invalid packs, code INVALID_PACK).
    Next: plan_framework with the chosen pack name and its variables.
    """
    return registry.list_templates(TEMPLATES_DIR).model_dump(mode="json")


@mcp.tool()
def plan_framework(
    pack: str,
    variables: dict[str, Any],
    classes: list[ClassRequest] | None = None,
    root: str = ".",
    exclude: list[str] | None = None,
) -> dict[str, Any]:
    """Build a file manifest for a new framework WITHOUT writing anything, for user approval.

    Call when: the user wants a framework scaffolded (or extended) and you know the pack.
    Do NOT call when: generating a single class in an existing framework (use generate_class).
    Args: pack: pack name from list_templates. variables: pack variables, e.g.
        {"base_package": "com.acme.qa"}; required ones must be supplied, others default.
        classes: optional [{kind, name, spec}] to plan alongside the scaffold.
        root: absolute path of the user's workspace folder (must exist).
        exclude: scaffold file paths the user removed from a previous manifest; re-plan with
        them so the new manifest (and approval) matches exactly what will be written.
    Returns: status; manifest_id; files [{path, source ("scaffold" | "kind:<kind>"),
        state ("new" | "exists")}]; instructions (follow them: show the table, get approval).
        Errors: ROOT_NOT_FOUND, UNKNOWN_PACK, MISSING_VARIABLE, UNKNOWN_VARIABLE,
        INVALID_VARIABLE, UNKNOWN_KIND, INVALID_NAME, DUPLICATE_CLASS, UNKNOWN_EXCLUDE,
        OUTSIDE_ROOT.
    Next: scaffold_framework, only after the user explicitly approves the manifest.
    """
    result = planner.plan_framework(
        pack, variables, classes or [], root, DATA_DIRS, manifests, exclude
    )
    return result.model_dump(mode="json")


@mcp.tool()
def scaffold_framework(manifest_id: str, dry_run: bool = False) -> dict[str, Any]:
    """Render the scaffold files (build file, base classes, config) of an approved manifest.

    Call when: the user has explicitly approved the manifest returned by plan_framework.
    Do NOT call when: the user has not approved, or asked for changes (re-run plan_framework).
    Args: manifest_id: id from plan_framework. dry_run: report what would be written, write nothing.
    Returns: status ("ok" | "partial"); dry_run; created [paths]; skipped [paths that already
        existed and were left untouched]; pending_classes [{kind, name, spec, target_path}] to
        generate next; errors; next_tool. Errors: MANIFEST_NOT_FOUND (plan again), ROOT_NOT_FOUND.
    Next: generate_class for each pending class.
    """
    return scaffolder.scaffold_framework(manifest_id, DATA_DIRS, manifests, dry_run).model_dump(
        mode="json"
    )


@mcp.tool()
def write_file(
    path: str, content: str, root: str = ".", overwrite: bool = False, dry_run: bool = False
) -> dict[str, Any]:
    """Safely write a file you generated into the user's workspace.

    Call when: saving a class body you completed (e.g. after generate_class) or another file.
    Do NOT call when: scaffolding a framework (use scaffold_framework) or editing a file the user
        did not ask to change.
    Args: path: path relative to root (absolute paths and '..' are refused). content: full file
        text. root: absolute path of the user's workspace folder. overwrite: replace an existing
        file; set true ONLY when the user explicitly approved replacing it. dry_run: validate only.
    Returns: {"status": "ok", "written": path, "dry_run": bool}, or an error with code EXISTS,
        OUTSIDE_ROOT, NOT_A_FILE, ROOT_NOT_FOUND or WRITE_FAILED.
    Next: validate.
    """
    return writer.write_file(root, path, content, overwrite, dry_run).model_dump(mode="json")


@mcp.tool()
def generate_class(kind: str, name: str, spec: str = "", root: str = ".") -> dict[str, Any]:
    """Return a class skeleton plus instructions for you to complete it. Writes nothing.

    Call when: adding one class (page, test, util, api_client...) to a project whose stack
        detect_project matched, including each pending_class after scaffold_framework.
    Do NOT call when: the project has no framework yet (plan_framework first), or to change
        only locators in an existing page (use add_locators).
    Args: kind: class kind supported by the pack (see list_templates). name: PascalCase class
        name, e.g. LoginPage. spec: the user's description of elements, actions and behaviour.
        root: absolute path of the user's workspace folder.
    Returns: status; pack; target_path (root-relative); exists (true: the class already exists,
        extend it instead of recreating it); skeleton (compilable code with TODO(llm) markers);
        related_classes [{name, kind, path, public_methods (signatures you may call)}];
        instructions (follow them); next_tool ("write_file"). Errors: ROOT_NOT_FOUND,
        INVALID_BUILD_FILE, NO_MATCHED_PACK, UNKNOWN_PACK, UNKNOWN_KIND, INVALID_NAME,
        MISSING_VARIABLE, INVALID_VARIABLE, OUTSIDE_ROOT, TEMPLATE_ERROR, PROMPT_ERROR.
    Next: write_file with the completed class.
    """
    return generator.generate_class(kind, name, spec, root, DATA_DIRS).model_dump(mode="json")


@mcp.tool()
def add_locators(
    page_class_path: str, locators: list[LocatorRequest], root: str = ".", dry_run: bool = False
) -> dict[str, Any]:
    """Insert only new, unique locators into an existing page class (Locator Agent).

    Call when: a Java (Selenium) or TypeScript (Playwright) page class exists and you chose
        locators for new elements, e.g. from HTML. Send them all; the server deduplicates.
    Do NOT call when: the page class does not exist yet (generate_class), or to change or
        remove existing locators (edit the file and write_file).
    Args: page_class_path: path relative to root, e.g. pages/LoginPage.ts. locators: [{name
        (camelCase + element suffix, e.g. signInButton), strategy, value, accessible_name?}];
        strategy: id | css | xpath | name | testid (data-testid value), plus role | label |
        placeholder | text for TypeScript; accessible_name: role's name option ("Sign in").
        root: absolute path of the user's workspace folder. dry_run: write nothing.
    Returns: status ("ok" | "partial": some entries rejected | "error"); page_class_path;
        dry_run; style (Java "by" | "findby"; TS "constructor" | "initializer", matching the
        class); added; skipped_duplicates [{name, reason: name_exists | value_exists,
        existing}]; renamed [{requested, name}]; errors: rejected entries with code
        BRITTLE_LOCATOR, INVALID_NAME, INVALID_STRATEGY or INVALID_LOCATOR. Tool failures:
        ROOT_NOT_FOUND, OUTSIDE_ROOT, FILE_NOT_FOUND, UNSUPPORTED_FILE, PARSE_ERROR,
        ENCODING_ERROR, CLASS_NOT_FOUND, UNSUPPORTED_LAYOUT, WRITE_FAILED.
    Next: validate.
    """
    result = locator_agent.add_locators(page_class_path, locators, root, dry_run)
    return result.model_dump(mode="json")


@mcp.tool()
def validate(
    root: str = ".", level: Literal["compile", "lint", "dryrun"] = "compile"
) -> dict[str, Any]:
    """Build the project and return compiler/lint errors as structured data. Writes nothing.

    Call when: after write_file or scaffold_framework, to check the code compiles; then fix the
        reported errors and call it again (at most 3 rounds).
    Do NOT call when: nothing changed since the last validate, or to run the test suite.
    Args: root: absolute path of the user's workspace folder. level: "compile" (maven: mvn
        compile + test-compile; gradle; npm: tsc --noEmit; python: compileall) or "lint"
        (python: ruff). "dryrun" is not supported by any build tool yet.
    Returns: status ("ok" | "error"); build_tool; level; command; errors [{file (root-relative),
        line, message, code: COMPILE | BUILD_CONFIG | DEPENDENCY | LINT | BUILD}] (first 50);
        summary, e.g. "3 errors in 2 files"; raw_tail (last 2 KB of output, context only).
        Tool failures: {"status":"error","errors":[...]} with code TOOLCHAIN_MISSING (build tool
        not installed: tell the user), TIMEOUT (over 300 s), UNSUPPORTED_LEVEL,
        UNSUPPORTED_BUILD_TOOL or ROOT_NOT_FOUND.
    Next: fix each error in its file and write_file (overwrite=true only for files you created
        or the user approved changing), then validate again.
    """
    return validator.validate(root, level).model_dump(mode="json")


def _resource_error(exc: ToolError) -> ResourceError:
    message = f"{exc.code}: {exc.message}"
    if exc.code in {"UNKNOWN_PACK", "UNKNOWN_KIND"}:
        return ResourceNotFoundError(message)
    return ResourceError(message)


@mcp.resource(
    "conventions://{pack}",
    name="conventions",
    description="House style (structure, naming, locators, assertions) for a template pack.",
    mime_type="text/markdown",
)
def conventions(pack: str) -> str:
    """Contents of conventions/<pack>.md."""
    try:
        return resources.read_conventions(DATA_DIRS, pack)
    except ToolError as exc:
        raise _resource_error(exc) from exc


@mcp.resource(
    "template://{pack}/{kind}",
    name="kind-template",
    description="Raw Jinja2 template a pack uses for one class kind, for reference.",
    mime_type="text/plain",
)
def kind_template(pack: str, kind: str) -> str:
    """Raw Jinja source of the pack's template for `kind`."""
    try:
        return resources.read_kind_template(DATA_DIRS, pack, kind)
    except ToolError as exc:
        raise _resource_error(exc) from exc


def _prompt_renderer(spec: PromptSpec) -> Callable[..., str]:
    def render(**arguments: str) -> str:
        return prompt_loader.render_spec(spec, arguments)

    return render


def _register_prompts() -> None:
    """Register every valid prompts/*.md file as an MCP prompt (slash command)."""
    specs, errors = prompt_loader.list_prompts(PROMPTS_DIR)
    for error in errors:
        logger.warning("Skipping invalid prompt %s: %s", error.file, error.message)
    for spec in specs:
        arguments = [
            PromptArgument(name=a.name, description=a.description, required=a.required)
            for a in spec.arguments
        ]
        prompt = Prompt(
            name=spec.name,
            title=None,
            description=spec.description,
            arguments=arguments,
            fn=_prompt_renderer(spec),
            context_kwarg=None,
        )
        mcp.add_prompt(prompt)


_register_prompts()


def main() -> None:
    """Console entry point: start the server over stdio."""
    configure_logging()
    logger.info("Starting %s %s over stdio", SERVER_NAME, __version__)
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
