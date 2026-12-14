import odenc.langs.lang_cond.compiler as compiler_cond
from odenc import Program
from odenc.interpreter import UnexpectedAstNode
from odenc.x86_ast import (
    X86Program,
    X86Block,
    Jump,
    JumpIf,
    AsmLabel,
    Comment,
    X86Function,
)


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

        ##counting references to know if we can remove labeæ
        references = {label: 0 for label in bodies}

        for label in bodies:
            block = get_block(label)

            for instr in block.get_instructions():
                match instr:
                    case Jump(target):
                        if target in references:
                            references[target] += 1

                    case JumpIf(_, target):
                        if target in references:
                            references[target] += 1

        for start in list(cfg.nodes):
            if start not in bodies or start in merged:
                continue
            ###check last if not uncoditional we stop
            current = start 
            front = get_block(start)

            while True:

                if not front.instrs:
                    break
                jump_index = next(
                        (
                            i for i in range(len(front.instrs) -1, -1, -1)
                            if not isinstance(front.instrs[i], (Comment, AsmLabel))
                            ),
                        None,
                        )
                if jump_index is None:
                    break
                last_instr = front.instrs[jump_index]

                if not isinstance(last_instr, Jump):
                    break

                ##finding target, it must not be current block and must still exist
                ##and cfg must confirm its a tail edge
                target = last_instr.label
                if target == "main":
                    break

                if target == start or target == current:
                    break
                if target not in bodies:
                    break
                if isinstance(bodies[target], X86Function):
                    break

                if not cfg.has_edge(current, target):
                    break

                if not cfg.edges[current, target]["tail"]:
                    break

                include_tail_label = references[target] > 1

                ##merge
                tail = get_block(target)

                new_block = self.fto_replace_tail_jump_block(
                    front, target, tail, include_tail_label
                )
                set_block(start, new_block)
                front = new_block

                ###delete merged block
                del bodies[target]
                merged.add(target)
                references[target] -= 1

                current = target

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
