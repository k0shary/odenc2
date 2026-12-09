import odenc.langs.lang_cond.compiler as compiler_cond
from odenc import Program
from odenc.interpreter import UnexpectedAstNode
from odenc.x86_ast import X86Program, X86Block, Jump, AsmLabel, Comment, X86Function


class Compiler(compiler_cond.Compiler):
    def compile_program(self, prog: Program) -> X86Program:
        prog = super().compile_program(prog)
        return self.fallthrough_opt_program(prog)

    def fallthrough_opt_program(self, prog: X86Program) -> X86Program:
        # You can use the following code to compute the CFG graph (either full, or only the tail-calls).
        # cfg = self.compute_control_flow_graph(prog, "main")
        # cfg_tail_only = self.compute_control_flow_graph(prog, "main", tail_only=True)

        # TODO implement your algorithm here
        cfg = self.compute_control_flow_graph(prog, "main")

        bodies = dict(prog.bodies)
        merged = set()

        def get_block(label):
            body = bodies[label]

            if isinstance(body, X86Function):
                return body.block 

            return body

        def set_block(label, block):
            body = bodies[label]

            if isinstance(body, X86Function):
                bodies[label] = X86Function(
                        block,
                        body.var_decls,
                        body.stack_frame_size, 
                        )
            else:
                bodies[label] = block
        for start in list(cfg.nodes):

            if start not in bodies or start in merged:
                continue


        return X86Program(bodies)






    def fto_replace_tail_jump_block(
        self, front: X86Block, tail_label: str, tail: X86Block, include_tail_label=False
    ) -> X86Block:
        match front.instrs[-1]:
            case Jump(label):
                assert label == tail_label
            case _:
                raise UnexpectedAstNode(front.instrs[-1])

        instrs = front.instrs[:-1]
        instrs.append(Comment(f"Inlined {tail_label}"))
        if include_tail_label:
            instrs.append(AsmLabel(tail_label))
        instrs += tail.instrs[:]

        return X86Block(instrs)
