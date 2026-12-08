from dataclasses import replace

import odenc.langs.lang_cond.compiler as compiler_cond
from odenc import Program
from odenc.ast import (
    AssignStmt,
    Block,
    BlockExpr,
    CMovIfThenElseExpr,
    CompareOp,
    Constant,
    Expr,
    IfStmt,
    IfThenElseExpr,
    Stmt,
    VarValue,
)
from odenc.langs.lang_cond_cmov.pretty import PrettyPrinter
from odenc.x86_ast import (
    Immediate,
    Instr,
    Location,
    Reg,
    Variable,
    X86Instr,
    X86Program,
)


class Compiler(compiler_cond.Compiler):
    def pretty_printer(self) -> PrettyPrinter:
        return PrettyPrinter()

    def compile_program(self, prog: Program) -> X86Program:
        prog_after_shrink = self.remap_ops_program(prog)
        prog_after_rco = self.rco_program(prog_after_shrink)
        prog_with_marked_ternary = self.mark_cmov_ternary_program(prog_after_rco)

        prog_after_explicate = self.explicate_program(prog_with_marked_ternary)
        prog_after_isel = self.isel_cprogram(prog_after_explicate)

        prog_after_ra = self.ra_program(prog_after_isel)
        prog_after_patch = self.patch_program(prog_after_ra)

        return prog_after_patch

    def mark_cmov_ternary_program(self, prog: Program) -> Program:
        body = replace(prog.body, block=self.mark_block(prog.body.block))
        return replace(prog, body=body)

    def mark_block(self, block: Block) -> Block:
        return Block([self.mark_stmt(stmt) for stmt in block.stmts])

    def mark_stmt(self, stmt: Stmt) -> Stmt:
        match stmt:
            case AssignStmt(
                name, IfThenElseExpr(CompareOp(left, right) as cond, yes, no)
            ) if all(
                isinstance(value, (Constant, VarValue))
                for value in (left, right, yes, no)
            ):
                return AssignStmt(name, CMovIfThenElseExpr(cond, yes, no))
            case AssignStmt(name, value):
                return AssignStmt(name, self.mark_expr(value))
            case IfStmt(cond, yes, no):
                return IfStmt(
                    self.mark_expr(cond), self.mark_block(yes), self.mark_block(no)
                )
            case _:
                return stmt

    def mark_expr(self, expr: Expr) -> Expr:
        match expr:
            case BlockExpr(before, value):
                return BlockExpr(self.mark_block(before), self.mark_expr(value))
            case IfThenElseExpr(cond, yes, no):
                return IfThenElseExpr(
                    self.mark_expr(cond), self.mark_expr(yes), self.mark_expr(no)
                )
            case _:
                return expr

    def isel_stmt(self, stmt: Stmt) -> list[X86Instr]:
        match stmt:
            case AssignStmt(name, CMovIfThenElseExpr(cond, yes, no)):
                left = self.isel_atomic_expr_to_arg(cond.left)
                right = self.isel_atomic_expr_to_arg(cond.right)
                yes = self.isel_atomic_expr_to_arg(yes)
                no = self.isel_atomic_expr_to_arg(no)
            case _:
                return super().isel_stmt(stmt)

        # Neither register can be assigned to an OdenC variable.
        temp_reg = Reg("rax")
        result_reg = Reg("r11")
        instrs = [
            Instr("movq", [left, temp_reg]),
            Instr("cmpq", [right, temp_reg]),
            # movq doesn't touch the flags from cmpq.
            Instr("movq", [no, result_reg]),
        ]
        if isinstance(yes, Immediate):
            instrs.append(Instr("movq", [yes, temp_reg]))
            yes = temp_reg
        suffix = self.isel_compare_cond_suffix(cond)
        instrs.append(Instr(f"cmov{suffix}q", [yes, result_reg]))
        # Keep the old destination around until cmov is done.
        instrs.append(Instr("movq", [result_reg, Variable(name)]))
        return instrs

    def la_instr_reads_from(self, instr: X86Instr) -> set[Location]:
        match instr:
            case Instr(mnemonic, [source, dest]) if mnemonic.startswith("cmov"):
                return self.la_argument_to_location(
                    source
                ) | self.la_argument_to_location(dest)
            case _:
                return super().la_instr_reads_from(instr)

    def patch_instr(self, instr: X86Instr) -> list[X86Instr]:
        match instr:
            case Instr("cmpq", [source, Immediate() as dest]):
                # The ordinary branch path can still leave a literal here.
                scratch = Reg("rax")
                return [
                    Instr("movq", [dest, scratch]),
                    Instr("cmpq", [source, scratch]),
                ]
            case _:
                return super().patch_instr(instr)
