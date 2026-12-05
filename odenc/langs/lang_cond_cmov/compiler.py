import odenc.langs.lang_cond.compiler as compiler_cond
from odenc import Program
from odenc.langs.lang_cond_cmov.pretty import PrettyPrinter
from odenc.x86_ast import Immediate, Instr, Reg, X86Instr, X86Program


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
        # TODO: Implement conversion of suitable IfThenElseExpr to CMovIfThenElseExpr
        return prog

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
