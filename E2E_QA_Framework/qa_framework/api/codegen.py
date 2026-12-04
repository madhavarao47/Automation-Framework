"""Code generation for API collections.

* ``generate_pytest`` - a PyTest module for this framework (``api_client`` fixture, shared
  assertions, schema validation, Allure steps).
* ``generate_rest_assured`` - a Maven project in the layout of the reference
  "Rest Assured + TestNG" suite (BaseTest, ConfigReader, testng.xml, one test class),
  extended with request specs, chaining, auth, JSON-path and schema assertions.
"""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass
from typing import Any

from qa_framework.api.collection import (
    ApiCollection,
    ApiRequest,
    Assertion,
    Auth,
    auth_for,
    parse_path,
    schema_dir,
)
from qa_framework.ui.codegen import format_code

PYTEST_DIR = "tests/api/generated"
_PLACEHOLDER = re.compile(r"\{\{([A-Za-z_]\w*)\}\}")


@dataclass(frozen=True)
class GeneratedFile:
    path: str  # project-relative (pytest) or archive-relative (Java) POSIX path
    content: str


def _uses_vars(value: Any) -> bool:
    return bool(_PLACEHOLDER.search(json.dumps(value))) or "${" in json.dumps(value)


def _pascal(name: str) -> str:
    return "".join(part.capitalize() for part in re.split(r"[^A-Za-z0-9]+", name) if part)


# --------------------------------------------------------------------------- pytest
def _py(value: Any) -> str:
    return repr(value)


def _wrap(expr: str, raw: Any) -> str:
    return f"resolve({expr}, variables)" if _uses_vars(raw) else expr


def _auth_lines(auth: Auth) -> tuple[list[str], str]:
    """Statements adding auth to ``headers`` and an extra ``auth=`` keyword, if any."""
    if auth.type == "bearer":
        return [
            f'headers["Authorization"] = "Bearer " + str(resolve({auth.token!r}, variables))'
        ], ""
    if auth.type == "api_key":
        return [f"headers[{auth.header!r}] = str(resolve({auth.value!r}, variables))"], ""
    if auth.type == "basic":
        pair = f"(str(resolve({auth.username!r}, variables)), str(resolve({auth.password!r}, variables)))"
        return [], f", auth={pair}"
    return [], ""


def _py_assertion(a: Assertion) -> list[str]:
    if a.type == "status":
        return [f"assert_status(response, {a.value[0] if len(a.value) == 1 else a.value})"]
    if a.type == "response_time":
        return [f"assert_response_time(response, {a.value})"]
    if a.type == "header":
        return [f"assert_header(response, {a.path!r}, {_wrap(_py(a.value), a.value)})"]
    if a.type == "body_contains":
        return [f"assert {_wrap(_py(a.value), a.value)} in response.text"]
    if a.type == "schema":
        return [f"assert_json_schema(response.json(), load_schema({a.value!r}))"]
    get = f"json_path(response.json(), {a.path!r})"
    if a.type == "json_exists":
        return [f"{get}  # raises if the path is missing"]
    if a.type == "json_type":
        return [
            f"assert json_type({get}) in {('number', 'integer') if a.value == 'number' else (a.value,)!r}"
        ]
    if a.type == "json_length":
        return [f"assert len({get}) == {a.value}"]
    if a.value is None or isinstance(a.value, bool):
        return [f"assert {get} is {a.value!r}"]
    return [f"assert {get} == {_wrap(_py(a.value), a.value)}"]


def generate_pytest(collection: ApiCollection) -> GeneratedFile:
    lines: list[str] = []
    for index, request in enumerate(collection.requests, 1):
        prefix = "" if request.enabled else "# (disabled) "
        body: list[str] = []
        has_headers = bool(request.headers) or auth_for(request, collection.auth).type in (
            "bearer",
            "api_key",
        )
        if has_headers:
            body.append(f"headers = {_wrap(_py(request.headers), request.headers)}")
        auth_stmts, auth_kw = _auth_lines(auth_for(request, collection.auth))
        body += auth_stmts
        args = [_wrap(_py(request.path), request.path)]
        if request.params:
            args.append(f"params={_wrap(_py(request.params), request.params)}")
        if has_headers:
            args.append("headers=headers")
        if request.body is not None:
            args.append(f"json={_wrap(_py(request.body), request.body)}")
        body.append(
            f"response = api_client.request({request.method!r}, {', '.join(args)}{auth_kw})"
        )
        for assertion in request.assertions:
            body += _py_assertion(assertion)
        for item in request.extract:
            source = (
                f"response.headers[{item.path!r}]" if item.source == "header"
                else f"json_path(response.json(), {item.path!r})"
            )  # fmt: skip
            body.append(f"variables[{item.var!r}] = {source}")
        lines.append(f"{prefix}with allure.step({f'{index}. {request.name}'!r}):")
        lines += [f"{prefix}    {stmt}" for stmt in body]
    steps = "\n".join(f"    {line}" for line in lines) or "    pass"
    helpers = ["json_path", "json_type", "load_schema", "resolve"]
    used = [h for h in helpers if f"{h}(" in steps]
    asserts = [a for a in ("assert_header", "assert_json_schema", "assert_response_time", "assert_status")
               if f"{a}(" in steps]  # fmt: skip
    uses_vars = "variables" in steps
    code = (
        f'"""API collection: {collection.name} ({len(collection.requests)} requests).\n\n'
        f"Generated from api_collections/{collection.name}.json. Regenerate instead of editing.\n"
        "Secrets come from the project's .env (${VAR}); {{var}} values chain between steps.\n"
        '"""\n\n' + ("from typing import Any\n\n" if uses_vars else "") + "import allure\n"
        "import pytest\n\n"
        + (f"from qa_framework.api.collection import {', '.join(used)}\n" if used else "")
        + "from qa_framework.core.api_client import APIClient\n"
        + (
            f"from qa_framework.utilities.assertions import {', '.join(asserts)}\n"
            if asserts
            else ""
        )
        + "\n\n"
        f"@allure.feature({('API ' + collection.name)!r})\n"
        "@pytest.mark.api\n"
        f"def test_{collection.name}(api_client: APIClient) -> None:\n"
        + (f"    variables: dict[str, Any] = {_py(collection.variables)}\n" if uses_vars else "")
        + f"{steps}\n"
    )
    return GeneratedFile(f"{PYTEST_DIR}/test_{collection.name}.py", format_code(code))


# --------------------------------------------------------------------------- REST Assured (Java)
def _j(value: str) -> str:
    """Java string literal (JSON escaping is valid Java for these characters)."""
    return json.dumps(str(value))


def _jr(value: Any) -> str:
    """Java expression for a value that may hold placeholders."""
    literal = _j(value)
    return f"resolve({literal})" if _uses_vars(value) else literal


def _gpath(path: str) -> str:
    tokens = parse_path(path)
    out = ""
    for token in tokens:
        if isinstance(token, int):
            out += f"[{token}]"
        elif re.fullmatch(r"[A-Za-z_]\w*", token):
            out += f".{token}" if out else token
        else:
            out += f"['{token}']" if out else f"'{token}'"
    return out or "$"


def _matcher(value: Any) -> str:
    if value is None:
        return "nullValue()"
    if isinstance(value, bool):
        return f"equalTo({str(value).lower()})"
    if isinstance(value, int):
        return f"equalTo({value})"
    if isinstance(value, float):
        return f"equalTo({value}f)"
    if isinstance(value, str):
        whole = _PLACEHOLDER.fullmatch(value)
        # var() keeps the extracted type (e.g. Integer ids); resolve() would turn it into text.
        return f"equalTo(var({_j(whole.group(1))}))" if whole else f"equalTo({_jr(value)})"
    return f'equalTo(JsonPath.from({_j(json.dumps(value))}).get("$"))'


_JAVA_TYPES = {
    "string": "instanceOf(String.class)", "integer": "instanceOf(Integer.class)",
    "number": "instanceOf(Number.class)", "boolean": "instanceOf(Boolean.class)",
    "array": "instanceOf(java.util.List.class)", "object": "instanceOf(java.util.Map.class)",
    "null": "nullValue()",
}  # fmt: skip


def _java_assertion(a: Assertion) -> str:
    if a.type == "status":
        if len(a.value) == 1:
            return f".statusCode({a.value[0]})"
        return f".statusCode(anyOf({', '.join(f'is({v})' for v in a.value)}))"
    if a.type == "response_time":
        return f".time(lessThan({a.value}L))"
    if a.type == "header":
        return f".header({_j(a.path)}, containsStringIgnoringCase({_jr(a.value)}))"
    if a.type == "body_contains":
        return f".body(containsString({_jr(a.value)}))"
    if a.type == "schema":
        return f'.body(matchesJsonSchemaInClasspath("schemas/{a.value}.json"))'
    path = _j(_gpath(a.path))
    if a.type == "json_exists":
        return f".body({path}, notNullValue())"
    if a.type == "json_type":
        return f".body({path}, {_JAVA_TYPES[a.value]})"
    if a.type == "json_length":
        gpath = _gpath(a.path)
        return f".body({_j('size()' if gpath == '$' else gpath + '.size()')}, equalTo({a.value}))"
    return f".body({path}, {_matcher(a.value)})"


def _java_method(
    index: int, request: ApiRequest, collection: ApiCollection, producers: dict[str, str]
) -> str:
    name = _java_name(index, request)
    given = [".spec(spec)"]
    auth = auth_for(request, collection.auth)
    if auth.type == "bearer":
        given.append(f'.header("Authorization", "Bearer " + resolve({_j(auth.token)}))')
    elif auth.type == "basic":
        given.append(
            f".auth().preemptive().basic({_jr(auth.username)}, resolve({_j(auth.password)}))"
        )
    elif auth.type == "api_key":
        given.append(f".header({_j(auth.header)}, resolve({_j(auth.value)}))")
    given += [f".header({_j(k)}, {_jr(v)})" for k, v in request.headers.items()]
    given += [f".queryParam({_j(k)}, {_jr(v)})" for k, v in request.params.items()]
    if request.body is not None:
        body = _j(json.dumps(request.body))
        given.append(
            f".body(resolveJson({body}))" if _uses_vars(request.body) else f".body({body})"
        )
    then = [_java_assertion(a) for a in request.assertions]
    extracts = [
        f"VARS.put({_j(e.var)}, "
        + (f"response.header({_j(e.path)})" if e.source == "header"
           else f"response.path({_j(_gpath(e.path))})")
        + ");"
        for e in request.extract
    ]  # fmt: skip
    enabled = "" if request.enabled else ", enabled = false"
    used = sorted(set(_PLACEHOLDER.findall(json.dumps(asdict(request)))))
    needs = sorted({producers[v] for v in used if v in producers and producers[v] != name})
    if needs:
        enabled += ", dependsOnMethods = {" + ", ".join(_j(n) for n in needs) + "}"
    for item in request.extract:
        producers[item.var] = name
    pad = "\n                "
    return (
        f"    @Test(priority = {index}, description = {_j(request.name)}{enabled})\n"
        f"    public void {name}() {{\n"
        f"        Response response = given(){pad}{pad.join(given)}\n"
        f"            .when(){pad}.{request.method.lower()}({_jr(request.path)})\n"
        f"            .then(){pad}{pad.join([*then, '.extract().response();'])}\n"
        + "".join(f"        {line}\n" for line in extracts)
        + "    }\n"
    )


def _java_name(index: int, request: ApiRequest) -> str:
    return f"step{index:02d}{_pascal(request.name) or request.method.capitalize()}"[:80]


_POM = """<?xml version="1.0" encoding="UTF-8"?>
<project xmlns="http://maven.apache.org/POM/4.0.0"
         xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"
         xsi:schemaLocation="http://maven.apache.org/POM/4.0.0 http://maven.apache.org/xsd/maven-4.0.0.xsd">
  <modelVersion>4.0.0</modelVersion>
  <groupId>com.apitest</groupId>
  <artifactId>{artifact}</artifactId>
  <version>1.0.0</version>

  <properties>
    <maven.compiler.source>17</maven.compiler.source>
    <maven.compiler.target>17</maven.compiler.target>
    <project.build.sourceEncoding>UTF-8</project.build.sourceEncoding>
    <rest-assured.version>5.4.0</rest-assured.version>
  </properties>

  <dependencies>
    <dependency>
      <groupId>io.rest-assured</groupId>
      <artifactId>rest-assured</artifactId>
      <version>${{rest-assured.version}}</version>
      <scope>test</scope>
    </dependency>
    <dependency>
      <groupId>io.rest-assured</groupId>
      <artifactId>json-schema-validator</artifactId>
      <version>${{rest-assured.version}}</version>
      <scope>test</scope>
    </dependency>
    <dependency>
      <groupId>org.testng</groupId>
      <artifactId>testng</artifactId>
      <version>7.10.2</version>
      <scope>test</scope>
    </dependency>
  </dependencies>

  <build>
    <plugins>
      <plugin>
        <groupId>org.apache.maven.plugins</groupId>
        <artifactId>maven-surefire-plugin</artifactId>
        <version>3.2.5</version>
        <configuration>
          <suiteXmlFiles>
            <suiteXmlFile>testng.xml</suiteXmlFile>
          </suiteXmlFiles>
        </configuration>
      </plugin>
    </plugins>
  </build>
</project>
"""

_TESTNG = """<!DOCTYPE suite SYSTEM "https://testng.org/testng-1.0.dtd">
<suite name="RegressionSuite">
  <test name="{test}" preserve-order="true">
    <classes>
      <class name="com.apitest.tests.{cls}"/>
    </classes>
  </test>
</suite>
"""

_BASE_TEST = r"""package com.apitest.base;

import com.apitest.config.ConfigReader;
import io.restassured.RestAssured;
import io.restassured.builder.RequestSpecBuilder;
import io.restassured.filter.log.LogDetail;
import io.restassured.http.ContentType;
import io.restassured.specification.RequestSpecification;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import org.testng.annotations.BeforeSuite;

public class BaseTest {
    /** Values extracted from earlier responses, shared by the chained steps ({{name}}). */
    protected static final Map<String, Object> VARS = new ConcurrentHashMap<>();
    protected static RequestSpecification spec;

    private static final Pattern WHOLE = Pattern.compile("\"\\{\\{(\\w+)\\}\\}\"");
    private static final Pattern PLACEHOLDER =
            Pattern.compile("\\{\\{(\\w+)\\}\\}|\\$\\{([A-Z][A-Z0-9_]*)\\}");

    @BeforeSuite
    public void globalSetup() {
        // -DbaseUrl=... overrides config.properties, like the reference suite.
        RestAssured.baseURI = System.getProperty("baseUrl", ConfigReader.get("baseUrl"));
        RestAssured.enableLoggingOfRequestAndResponseIfValidationFails(LogDetail.ALL);
        spec = new RequestSpecBuilder()
                .setContentType(ContentType.JSON)
                .setAccept(ContentType.JSON)
                .build();
        VARS.clear();
{variables}    }

    /** Replaces {{var}} with extracted values and ${ENV} with environment variables. */
    protected static String resolve(String text) {
        Matcher m = PLACEHOLDER.matcher(text);
        StringBuilder out = new StringBuilder();
        while (m.find()) {
            String value = m.group(1) != null ? String.valueOf(var(m.group(1))) : env(m.group(2));
            m.appendReplacement(out, Matcher.quoteReplacement(value));
        }
        m.appendTail(out);
        return out.toString();
    }

    /** Like resolve() for JSON bodies: "{{id}}" becomes 42 (not "42") for numbers/booleans. */
    protected static String resolveJson(String json) {
        Matcher m = WHOLE.matcher(json);
        StringBuilder out = new StringBuilder();
        while (m.find()) {
            Object value = var(m.group(1));
            String literal = value instanceof Number || value instanceof Boolean
                    ? String.valueOf(value)
                    : "\"" + String.valueOf(value).replace("\\", "\\\\").replace("\"", "\\\"") + "\"";
            m.appendReplacement(out, Matcher.quoteReplacement(literal));
        }
        m.appendTail(out);
        return resolve(out.toString());
    }

    protected static Object var(String name) {
        if (!VARS.containsKey(name)) {
            throw new IllegalStateException("Variable {{" + name + "}} not set; did an earlier step fail?");
        }
        return VARS.get(name);
    }

    private static String env(String name) {
        String value = System.getenv(name);
        if (value == null) {
            throw new IllegalStateException("Environment variable " + name + " is not set");
        }
        return value;
    }
}
"""

_CONFIG_READER = """package com.apitest.config;

import java.io.InputStream;
import java.util.Properties;

public final class ConfigReader {
    private static final Properties PROPS = new Properties();

    static {
        String env = System.getProperty("env", "{environment}");
        load("config.properties");
        load("config-" + env + ".properties");
    }

    private ConfigReader() { }

    private static void load(String resource) {
        try (InputStream in = ConfigReader.class.getClassLoader().getResourceAsStream(resource)) {
            if (in != null) {
                PROPS.load(in);
            }
        } catch (Exception e) {
            throw new IllegalStateException("Cannot read " + resource, e);
        }
    }

    public static String get(String key) {
        return PROPS.getProperty(key);
    }
}
"""


def _env_names(collection: ApiCollection) -> list[str]:
    text = json.dumps(collection.to_dict())
    return sorted(set(re.findall(r"\$\{([A-Z][A-Z0-9_]*)\}", text)))


def generate_rest_assured(
    collection: ApiCollection, base_url: str, environments: dict[str, str] | None = None
) -> list[GeneratedFile]:
    """Maven project files; ``environments`` maps env name -> API base URL."""
    cls = f"{_pascal(collection.name)}Test"
    env_names = _env_names(collection)
    variables = "".join(
        f"        VARS.put({_j(k)}, {_j(v) if isinstance(v, str) else json.dumps(v)});\n"
        for k, v in collection.variables.items()
        if isinstance(v, str | int | float | bool)
    )
    producers: dict[str, str] = {}
    methods = "\n".join(
        _java_method(i, r, collection, producers) for i, r in enumerate(collection.requests, 1)
    )
    test_class = (
        "package com.apitest.tests;\n\n"
        "import static io.restassured.RestAssured.given;\n"
        "import static io.restassured.module.jsv.JsonSchemaValidator.matchesJsonSchemaInClasspath;\n"
        "import static org.hamcrest.Matchers.*;\n\n"
        "import com.apitest.base.BaseTest;\n"
        "import io.restassured.path.json.JsonPath;\n"
        "import io.restassured.response.Response;\n"
        "import org.testng.annotations.Test;\n\n"
        f"/** Generated from api_collections/{collection.name}.json - regenerate instead of editing. */\n"
        f"public class {cls} extends BaseTest {{\n\n{methods}}}\n"
    )
    files = [
        GeneratedFile("pom.xml", _POM.format(artifact=collection.name.replace("_", "-"))),
        GeneratedFile("testng.xml", _TESTNG.format(test=_pascal(collection.name), cls=cls)),
        GeneratedFile(
            "src/test/java/com/apitest/base/BaseTest.java",
            _BASE_TEST.replace("{variables}", variables),
        ),  # fmt: skip
        GeneratedFile(
            "src/test/java/com/apitest/config/ConfigReader.java",
            _CONFIG_READER.replace("{environment}", "qa"),
        ),  # fmt: skip
        GeneratedFile(f"src/test/java/com/apitest/tests/{cls}.java", test_class),
        GeneratedFile(
            "src/test/resources/config.properties", f"baseUrl={base_url}\nenvironment=qa\n"
        ),  # fmt: skip
    ]
    for env, url in sorted((environments or {}).items()):
        files.append(
            GeneratedFile(f"src/test/resources/config-{env}.properties", f"baseUrl={url}\n")
        )
    for name in sorted(
        {a.value for r in collection.requests for a in r.assertions if a.type == "schema"}
    ):
        path = schema_dir() / f"{name}.json"
        if path.is_file():
            files.append(GeneratedFile(f"src/test/resources/schemas/{name}.json",
                                       path.read_text(encoding="utf-8")))  # fmt: skip
    secrets = "".join(f"export {n}=...\n" for n in env_names)
    files.append(GeneratedFile("README.md", (
        f"# Rest Assured + TestNG Suite: {collection.name}\n\n"
        f"Generated by the Unified QA Framework from `api_collections/{collection.name}.json`.\n\n"
        "## Included\n- Base Test Class (request spec, variable chaining, `${ENV}` secrets)\n"
        "- Config Reader (`config.properties`, per-environment overrides)\n"
        f"- TestNG Suite XML\n- Generated Test Class `{cls}` (one ordered test per request)\n"
        + ("- JSON schemas in `src/test/resources/schemas/`\n" if any(
            f.path.startswith("src/test/resources/schemas/") for f in files) else "")
        + "\n## Run the suite\n```bash\n"
        + secrets
        + "mvn clean test                      # baseUrl from config.properties\n"
        "mvn clean test -Denv=staging        # config-staging.properties\n"
        "mvn clean test -DbaseUrl=https://...  # explicit override\n```\n"
    )))  # fmt: skip
    return files
