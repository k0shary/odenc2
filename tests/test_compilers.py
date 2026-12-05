import subprocess as sp
import tempfile
import unittest
from pathlib import Path

from odenc.ast import AssignStmt, BlockExpr, CMovIfThenElseExpr, IfStmt, IfThenElseExpr
from odenc.interpreter.io import MockIo
from odenc.langs import LangCmp, LangCond, LangCondCMov, LangOps, Language, LangVar
from tests.utils import load_test_program, search_test_programs_for

IGNORED_EXPECTIONS = ["VariableAlreadyDeclared", "UnknownVariable"]


class CompilersTest(unittest.TestCase):
    def test_var(self):
        self.compiler_test(LangVar())

    def test_ops(self):
        self.compiler_test(LangOps())

    def test_cmp(self):
        self.compiler_test(LangCmp())

    def test_cond(self):
        self.compiler_test(LangCond(), rco_test=False)

    def test_cond_cmov(self):
        self.compiler_test(LangCondCMov(), rco_test=False)

    def test_mark_cmov_ternary(self):
        lang = LangCondCMov()
        compiler = lang.compiler()
        program = lang.parse(
            """
            var x, y, t;
            t = (x < y) ? 1 : 2;
            t = x ? 1 : 2;
            t = (x < y) ? input() : 2;
            t = (x < y && y < t) ? 1 : 2;
            if (x != y) { t = (x == y) ? y : x; } else { t = 0; }
            """
        )
        program = compiler.rco_program(compiler.remap_ops_program(program))
        marked = compiler.mark_cmov_ternary_program(program)
        first, bare, effectful, compound, nested = marked.body.block.stmts

        self.assertIsInstance(first.value, CMovIfThenElseExpr)
        for assignment in (bare, effectful, compound):
            self.assertIsInstance(assignment.value, IfThenElseExpr)
        self.assertIsInstance(nested, IfStmt)
        self.assertIsInstance(nested.true.stmts[0].value, CMovIfThenElseExpr)

    def test_mark_cmov_in_blocks_and_after_rco(self):
        lang = LangCondCMov()
        compiler = lang.compiler()
        examples = Path(__file__).resolve().parents[1] / "progs" / "cond_cmov"

        def marked_statements(filename):
            program = lang.parse(load_test_program(examples / filename)["code"])
            program = compiler.rco_program(compiler.remap_ops_program(program))
            return compiler.mark_cmov_ternary_program(program).body.block.stmts

        first_if, second_if = [
            stmt for stmt in marked_statements("test7.odc") if isinstance(stmt, IfStmt)
        ]
        for stmt in (first_if, second_if):
            for block in (stmt.true, stmt.false):
                (assignment,) = block.stmts
                self.assertIsInstance(assignment, AssignStmt)
                self.assertIsInstance(assignment.value, CMovIfThenElseExpr)

        true_arith, false_arith, compare_arith = [
            stmt.value
            for stmt in marked_statements("test8.odc")
            if isinstance(stmt, AssignStmt) and stmt.name == "t"
        ]
        self.assertIsInstance(true_arith, IfThenElseExpr)
        self.assertIsInstance(true_arith.true, BlockExpr)
        self.assertIsInstance(false_arith, IfThenElseExpr)
        self.assertIsInstance(false_arith.false, BlockExpr)
        self.assertIsInstance(compare_arith, CMovIfThenElseExpr)

    def compiler_test(self, lang: Language, rco_test=True, remap_ops_test=True):
        prog_files = search_test_programs_for(lang)
        assert len(prog_files) > 0, "No programs found"

        for prog_path in prog_files:
            if rco_test:
                with self.subTest(
                    language=lang.name(), program=prog_path, modifier="rco"
                ):
                    self.rco_keeps_semantics(lang, prog_path)

            with self.subTest(language=lang.name(), program=prog_path):
                self.compile_and_execute(lang, prog_path)

    def rco_keeps_semantics(self, lang: Language, prog_path: Path):
        prog = load_test_program(prog_path)
        io = MockIo(prog["in"][:])

        if prog.get("uninitialized") or prog.get("expected_err") in IGNORED_EXPECTIONS:
            return

        try:
            ast = lang.parse(prog["code"])
            compiler = lang.import_module("compiler").Compiler()

            if callable(getattr(self, "remap_ops_program", None)):
                ast = compiler.remap_ops_program(ast)

            nco_ast = compiler.rco_program(ast)

            lang.interpret(nco_ast, io=io)
            self.assertIsNone(prog.get("expected_err"), prog)

        except Exception as exception:
            self.assertEqual(
                type(exception).__name__, prog.get("expected_err"), (exception, prog)
            )
            return

        self.assertIsNone(prog.get("expected_err"), prog)
        self.assertEqual(io.outputs, prog["expected_out"], prog)

    def compile_and_execute(self, lang: Language, prog_path: Path):
        prog = load_test_program(prog_path)

        if prog.get("uninitialized"):
            return

        if prog.get("expected_err") in IGNORED_EXPECTIONS:
            return

        with tempfile.NamedTemporaryFile(delete_on_close=False) as tmp_exec:
            tmp_exec.close()
            executable_path = Path(tmp_exec.name)

            try:
                lang.compile_and_link(prog["code"], executable_path)
                proc = sp.Popen([executable_path], stdin=sp.PIPE, stdout=sp.PIPE)

                stdout, _ = proc.communicate(
                    "".join([f"{i}\n" for i in prog["in"]]).encode("ascii"), timeout=1
                )
            except sp.TimeoutExpired:
                proc.kill()

            except Exception as exception:
                self.assertEqual(
                    type(exception).__name__,
                    prog.get("expected_err"),
                    (exception, prog),
                )
                return

            output = [int(line.strip()) for line in stdout.decode().splitlines()]

            self.assertEqual(output, prog["expected_out"], prog)
