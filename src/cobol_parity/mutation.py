"""Java mutation testing: BigDecimal/COBOL-specific mutators and PIT (pitest) integration."""

from __future__ import annotations

import re
import shutil
import subprocess
import tempfile
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Any

from cobol_parity.comparator import compare_outputs
from cobol_parity.contract import ExecutionMode, ModuleContract, PicKind
from cobol_parity.runner import RunnerError
from cobol_parity.runners.java import JavaRunner

_PACKAGE_RE = re.compile(r"^\s*package\s+([a-zA-Z0-9_.]+)\s*;", re.MULTILINE)


@dataclass(frozen=True)
class MutantResult:
    """Result of executing one Java mutant against the COBOL oracle."""

    id: str
    operator: str
    line_number: int
    description: str
    status: str  # KILLED | SURVIVED | COMPILE_ERROR | TIMED_OUT


@dataclass(frozen=True)
class MutationReport:
    """Aggregated Java mutation testing results."""

    engine: str
    total_mutants: int
    killed_mutants: int
    survived_mutants: int
    mutation_score: float
    mutants: list[MutantResult]


_MUTATION_RULES: list[tuple[str, re.Pattern[str], str, str]] = [
    (
        "rounding_down_to_half_up",
        re.compile(r"RoundingMode\.DOWN\b"),
        "RoundingMode.HALF_UP",
        "Replace RoundingMode.DOWN with RoundingMode.HALF_UP",
    ),
    (
        "rounding_down_to_ceiling",
        re.compile(r"RoundingMode\.DOWN\b"),
        "RoundingMode.CEILING",
        "Replace RoundingMode.DOWN with RoundingMode.CEILING",
    ),
    (
        "rounding_half_up_to_down",
        re.compile(r"RoundingMode\.HALF_UP\b"),
        "RoundingMode.DOWN",
        "Replace RoundingMode.HALF_UP with RoundingMode.DOWN",
    ),
    (
        "boundary_le_to_lt",
        re.compile(r"(<=\s*0\b|<=\s*[a-zA-Z_])"),
        None,  # handled dynamically
        "Relax <= boundary to <",
    ),
    (
        "boundary_lt_to_le",
        re.compile(r"\.compareTo\(([^)]+)\)\s*<\s*0\b"),
        r".compareTo(\1) <= 0",
        "Tighten compareTo(...) < 0 to <= 0",
    ),
    (
        "boundary_gt_to_ge",
        re.compile(r"\.compareTo\(([^)]+)\)\s*>\s*0\b"),
        r".compareTo(\1) >= 0",
        "Relax compareTo(...) > 0 to >= 0",
    ),
    (
        "bigdecimal_sub_to_add",
        re.compile(r"\.subtract\("),
        ".add(",
        "Replace BigDecimal.subtract with BigDecimal.add",
    ),
    (
        "bigdecimal_add_to_sub",
        re.compile(r"\.add\("),
        ".subtract(",
        "Replace BigDecimal.add with BigDecimal.subtract",
    ),
    (
        "remove_string_trim",
        re.compile(r"\.trim\(\)"),
        "",
        "Remove .trim() normalization on string field",
    ),
    (
        "negate_equals_condition",
        re.compile(r'("GOLD"|"OK"|"ER")\.equals\('),
        r'!\1.equals(',
        "Invert string equality check",
    ),
]


def generate_java_mutants(java_source: str) -> list[tuple[str, int, str, str]]:
    """Generate single-line mutated Java source variants."""
    lines = java_source.splitlines(keepends=True)
    mutants: list[tuple[str, int, str, str]] = []

    for line_idx, line in enumerate(lines, start=1):
        stripped = line.strip()
        if stripped.startswith("//") or stripped.startswith("/*") or stripped.startswith("*"):
            continue
        for op_name, pattern, repl, desc in _MUTATION_RULES:
            for match in pattern.finditer(line):
                if op_name == "boundary_le_to_lt":
                    replacement_line = (
                        line[: match.start()]
                        + match.group(0).replace("<=", "<", 1)
                        + line[match.end() :]
                    )
                else:
                    assert repl is not None
                    mutated_segment = pattern.sub(repl, match.group(0), count=1)
                    replacement_line = (
                        line[: match.start()] + mutated_segment + line[match.end() :]
                    )
                if replacement_line == line:
                    continue
                new_lines = list(lines)
                new_lines[line_idx - 1] = replacement_line
                mutants.append((op_name, line_idx, desc, "".join(new_lines)))

    return mutants


class BigDecimalMutator:
    """Runs COBOL-specific Java mutants against the verified COBOL oracle."""

    def run(
        self,
        contract: ModuleContract,
        java_source: Path,
        inputs: list[dict[str, Any]],
        oracle_outputs: list[dict[str, Any]],
        class_name: str | None = None,
        max_mutants: int = 30,
    ) -> MutationReport:
        src_path = Path(java_source).resolve()
        src_text = src_path.read_text(encoding="utf-8")
        target_class = class_name or src_path.stem
        candidates = generate_java_mutants(src_text)[:max_mutants]

        results: list[MutantResult] = []
        killed = 0
        survived = 0

        with tempfile.TemporaryDirectory(prefix="cobol_parity_mutants_") as tmp:
            tmp_dir = Path(tmp)
            for idx, (op_name, line_no, desc, mutated_src) in enumerate(candidates, start=1):
                mutant_id = f"M{idx:03d}"
                mutant_path = tmp_dir / f"{target_class}.java"
                mutant_path.write_text(mutated_src, encoding="utf-8")

                runner = JavaRunner(source_path=mutant_path, class_name=target_class)
                try:
                    actual_outputs = runner.run_batch(contract, inputs)
                except RunnerError as exc:
                    msg = str(exc)
                    if "compilation failed" in msg.lower():
                        results.append(
                            MutantResult(
                                id=mutant_id,
                                operator=op_name,
                                line_number=line_no,
                                description=desc,
                                status="COMPILE_ERROR",
                            )
                        )
                    else:
                        killed += 1
                        results.append(
                            MutantResult(
                                id=mutant_id,
                                operator=op_name,
                                line_number=line_no,
                                description=desc,
                                status="KILLED",
                            )
                        )
                    continue
                finally:
                    runner.close()

                detected = False
                for exp, act in zip(oracle_outputs, actual_outputs, strict=True):
                    if compare_outputs(contract.output_record, exp, act, contract.compare_rules):
                        detected = True
                        break

                if detected:
                    killed += 1
                    status = "KILLED"
                else:
                    survived += 1
                    status = "SURVIVED"

                results.append(
                    MutantResult(
                        id=mutant_id,
                        operator=op_name,
                        line_number=line_no,
                        description=desc,
                        status=status,
                    )
                )

        valid_total = killed + survived
        score = (killed / valid_total) if valid_total > 0 else 0.0
        return MutationReport(
            engine="BigDecimalMutator",
            total_mutants=valid_total,
            killed_mutants=killed,
            survived_mutants=survived,
            mutation_score=score,
            mutants=results,
        )


def _java_literal(val: Any, is_alpha: bool) -> str:
    if is_alpha:
        escaped = str(val).replace("\\", "\\\\").replace('"', '\\"')
        return f'"{escaped}"'
    return f'new BigDecimal("{val}")'


class PitestIntegration:
    """PIT (pitest) Maven project generator and XML report parser."""

    @staticmethod
    def generate_pitest_project(
        workdir: Path,
        contract: ModuleContract,
        java_source: Path,
        inputs: list[dict[str, Any]],
        oracle_outputs: list[dict[str, Any]],
        class_name: str | None = None,
    ) -> Path:
        if contract.mode != ExecutionMode.SUBPROGRAM:
            raise ValueError("PIT project generator expects execute(Map) subprogram interface")

        root = Path(workdir)
        src_text = Path(java_source).read_text(encoding="utf-8")
        target_class = class_name or Path(java_source).stem
        pkg_match = _PACKAGE_RE.search(src_text)
        package_name = pkg_match.group(1) if pkg_match else "com.cobolparity.generated"

        pkg_rel = Path(*package_name.split("."))
        main_dir = root / "src" / "main" / "java" / pkg_rel
        test_dir = root / "src" / "test" / "java" / pkg_rel
        main_dir.mkdir(parents=True, exist_ok=True)
        test_dir.mkdir(parents=True, exist_ok=True)

        if pkg_match is None:
            main_src = f"package {package_name};\n\n{src_text}"
        else:
            main_src = src_text
        (main_dir / f"{target_class}.java").write_text(main_src, encoding="utf-8")

        pom_xml = f"""<project xmlns="http://maven.apache.org/POM/4.0.0"
         xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"
         xsi:schemaLocation="http://maven.apache.org/POM/4.0.0 http://maven.apache.org/xsd/maven-4.0.0.xsd">
  <modelVersion>4.0.0</modelVersion>
  <groupId>com.cobolparity</groupId>
  <artifactId>{contract.name.replace('_', '-')}-pit</artifactId>
  <version>0.1.0</version>
  <properties>
    <maven.compiler.source>21</maven.compiler.source>
    <maven.compiler.target>21</maven.compiler.target>
    <project.build.sourceEncoding>UTF-8</project.build.sourceEncoding>
  </properties>
  <dependencies>
    <dependency>
      <groupId>org.junit.jupiter</groupId>
      <artifactId>junit-jupiter</artifactId>
      <version>5.10.2</version>
      <scope>test</scope>
    </dependency>
  </dependencies>
  <build>
    <plugins>
      <plugin>
        <groupId>org.apache.maven.plugins</groupId>
        <artifactId>maven-surefire-plugin</artifactId>
        <version>3.2.5</version>
      </plugin>
      <plugin>
        <groupId>org.pitest</groupId>
        <artifactId>pitest-maven</artifactId>
        <version>1.15.8</version>
        <dependencies>
          <dependency>
            <groupId>org.pitest</groupId>
            <artifactId>pitest-junit5-plugin</artifactId>
            <version>1.2.1</version>
          </dependency>
        </dependencies>
        <configuration>
          <outputFormats>
            <outputFormat>XML</outputFormat>
          </outputFormats>
          <targetClasses>
            <param>{package_name}.{target_class}</param>
          </targetClasses>
          <targetTests>
            <param>{package_name}.ParityOracleTest</param>
          </targetTests>
        </configuration>
      </plugin>
    </plugins>
  </build>
</project>
"""
        (root / "pom.xml").write_text(pom_xml, encoding="utf-8")

        assertions: list[str] = []
        for idx, (inp, exp) in enumerate(zip(inputs, oracle_outputs, strict=True)):
            assertions.append(f"        // Case {idx}")
            assertions.append("        {")
            assertions.append("            Map<String, Object> in = new LinkedHashMap<>();")
            for f in contract.input_record.data_fields:
                lit = _java_literal(inp[f.name], f.kind == PicKind.ALPHANUMERIC)
                assertions.append(f'            in.put("{f.name}", {lit});')
            assertions.append(f"            Map<String, Object> out = {target_class}.execute(in);")
            for f in contract.output_record.data_fields:
                if f.kind == PicKind.ALPHANUMERIC:
                    expected_str = str(exp[f.name]).rstrip()
                    assertions.append(
                        f'            assertEquals("{expected_str}", out.get("{f.name}").toString().stripTrailing());'
                    )
                else:
                    exp_dec = Decimal(str(exp[f.name]))
                    assertions.append(
                        f'            assertEquals(0, new BigDecimal("{exp_dec}").compareTo((BigDecimal) out.get("{f.name}")));'
                    )
            assertions.append("        }")

        test_src = f"""package {package_name};

import org.junit.jupiter.api.Test;
import java.math.BigDecimal;
import java.util.LinkedHashMap;
import java.util.Map;
import static org.junit.jupiter.api.Assertions.assertEquals;

public class ParityOracleTest {{
    @Test
    void matchesCobolOracle() {{
{chr(10).join(assertions)}
    }}
}}
"""
        (test_dir / "ParityOracleTest.java").write_text(test_src, encoding="utf-8")
        return root

    @staticmethod
    def parse_pitest_mutations_xml(xml_text: str) -> MutationReport:
        """Parse PIT's mutations.xml report into a MutationReport."""
        root = ET.fromstring(xml_text)
        mutants: list[MutantResult] = []
        killed = 0
        survived = 0
        for idx, node in enumerate(root.findall("mutation"), start=1):
            raw_status = (node.attrib.get("status") or "").upper()
            detected = node.attrib.get("detected", "false").lower() == "true"
            mutator = (node.findtext("mutator") or "unknown").split(".")[-1]
            line_no = int(node.findtext("lineNumber") or "0")
            desc = node.findtext("description") or mutator
            if detected or raw_status == "KILLED":
                status = "KILLED"
                killed += 1
            elif raw_status == "TIMED_OUT":
                status = "TIMED_OUT"
                killed += 1
            else:
                status = "SURVIVED"
                survived += 1
            mutants.append(
                MutantResult(
                    id=f"PIT{idx:03d}",
                    operator=mutator,
                    line_number=line_no,
                    description=desc,
                    status=status,
                )
            )
        total = killed + survived
        return MutationReport(
            engine="PIT",
            total_mutants=total,
            killed_mutants=killed,
            survived_mutants=survived,
            mutation_score=(killed / total) if total > 0 else 0.0,
            mutants=mutants,
        )

    @classmethod
    def run_pitest(
        cls,
        contract: ModuleContract,
        java_source: Path,
        inputs: list[dict[str, Any]],
        oracle_outputs: list[dict[str, Any]],
        class_name: str | None = None,
    ) -> MutationReport:
        mvn_bin = shutil.which("mvn")
        if mvn_bin is None:
            raise RuntimeError("Maven ('mvn') not found on PATH; cannot run PIT")

        with tempfile.TemporaryDirectory(prefix="cobol_parity_pit_") as tmp:
            proj = cls.generate_pitest_project(
                Path(tmp),
                contract,
                java_source,
                inputs,
                oracle_outputs,
                class_name=class_name,
            )
            res = subprocess.run(
                [mvn_bin, "-q", "test-compile", "org.pitest:pitest-maven:mutationCoverage"],
                cwd=proj,
                capture_output=True,
                text=True,
                check=False,
            )
            if res.returncode != 0:
                raise RuntimeError(f"PIT execution failed:\n{res.stdout}\n{res.stderr}")
            xml_files = list((proj / "target" / "pit-reports").rglob("mutations.xml"))
            if not xml_files:
                raise RuntimeError("PIT did not produce mutations.xml")
            return cls.parse_pitest_mutations_xml(xml_files[0].read_text(encoding="utf-8"))


def run_mutation_suite(
    contract: ModuleContract,
    java_source: Path,
    inputs: list[dict[str, Any]],
    oracle_outputs: list[dict[str, Any]],
    class_name: str | None = None,
    use_pitest: bool = False,
) -> MutationReport:
    """Run BigDecimalMutator and optionally combine with PIT if Maven is available."""
    bd_report = BigDecimalMutator().run(
        contract,
        java_source,
        inputs,
        oracle_outputs,
        class_name=class_name,
    )
    if not use_pitest or shutil.which("mvn") is None:
        return bd_report

    pit_report = PitestIntegration.run_pitest(
        contract,
        java_source,
        inputs,
        oracle_outputs,
        class_name=class_name,
    )
    combined = list(bd_report.mutants) + list(pit_report.mutants)
    killed = bd_report.killed_mutants + pit_report.killed_mutants
    survived = bd_report.survived_mutants + pit_report.survived_mutants
    total = killed + survived
    return MutationReport(
        engine="BigDecimalMutator+PIT",
        total_mutants=total,
        killed_mutants=killed,
        survived_mutants=survived,
        mutation_score=(killed / total) if total > 0 else 0.0,
        mutants=combined,
    )
