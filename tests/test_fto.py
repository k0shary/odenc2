from odenc.langs.lang_cond_fto.compiler import Compiler
from odenc.x86_ast import X86Block, Jump, AsmLabel, Comment, X86Program, JumpIf


def test_simple_fallthrough_merge():
    compiler = Compiler()

    front = X86Block([
        Comment("front"),
        Jump("block2"),
    ])

    tail = X86Block([
        Comment("tail"),
    ])

    result = compiler.fto_replace_tail_jump_block(
        front, "block2", tail, False
    )

    assert isinstance(result.instrs[-1], Comment)
    assert not any(
        isinstance(instr, Jump) for instr in result.instrs
    )


def test_preserve_target_label():
    compiler = Compiler()

    front = X86Block([Jump("block2")])
    tail = X86Block([Comment("tail")])

    result = compiler.fto_replace_tail_jump_block(
        front, "block2", tail, True
    )

    assert any(
        isinstance(instr, AsmLabel)
        for instr in result.instrs
    )

def test_fallthrough_opt_program_merges_blocks():
    compiler = Compiler()

    prog = X86Program({
        "main": X86Block([
            Comment("front"),
            Jump("block2"),
        ]),
        "block2": X86Block([
            Comment("tail"),
        ]),
    })

    result = compiler.fallthrough_opt_program(prog)

    assert "block2" not in result.bodies

    main_block = result.get_block("main")

    assert not any(
        isinstance(instr, Jump) and instr.label == "block2"
        for instr in main_block.instrs
    )


def test_fallthrough_opt_program_preserves_referenced_label():
    compiler = Compiler()

    prog = X86Program({
        "main": X86Block([
            Jump("block3"),
        ]),
        "block3": X86Block([
            Jump("block2"),
        ]),
        "block2": X86Block([
            Comment("tail"),
        ]),
    })

    result = compiler.fallthrough_opt_program(prog)

    main_block = result.get_block("main")

    ###block3 should be merged into main
    assert "block3" not in result.bodies

    #same here
    assert "block2" not in result.bodies

    #no jumps should remain
    assert not any(
        isinstance(instr, Jump)
        for instr in main_block.instrs
    )

    ###the tail comment should survive
    assert any(
        isinstance(instr, Comment) and instr.text == "tail"
        for instr in main_block.instrs
    )


def test_shared_target_is_preserved():
    compiler = Compiler()

    prog = X86Program({
        "main": X86Block([
            Jump("block2"),
        ]),
        "block2": X86Block([
            Jump("block3"),
        ]),
        "block3": X86Block([
            Comment("shared"),
        ]),
        "other": X86Block([
            Jump("block3"),
        ]),
    })

    result = compiler.fallthrough_opt_program(prog)

    assert "block2" not in result.bodies
    assert "block3" not in result.bodies

    main_block = result.get_block("main")

    ##the label must survive inside the merged block
    assert any(
        isinstance(instr, AsmLabel) and instr.label == "block3"
        for instr in main_block.instrs
    )

    #the other block must keep its jump
    assert any(
        isinstance(instr, Jump) and instr.label == "block3"
        for instr in result.get_block("other").instrs
    )

def test_three_block_chain_merges():
    compiler = Compiler()

    prog = X86Program({
        "main": X86Block([
            Comment("block A"),
            Jump("block_b"),
        ]),
        "block_b": X86Block([
            Comment("block B"),
            Jump("block_c"),
        ]),
        "block_c": X86Block([
            Comment("block C"),
        ]),
    })

    result = compiler.fallthrough_opt_program(prog)

    ##both target blocks should have been merged into main
    assert "block_b" not in result.bodies
    assert "block_c" not in result.bodies

    main_block = result.get_block("main")

    ###no remainig uncoditional jumps
    assert not any(
        isinstance(instr, Jump)
        for instr in main_block.instrs
    )

    comments = [
        instr.text
        for instr in main_block.instrs
        if isinstance(instr, Comment)
    ]

    assert "block A" in comments
    assert "block B" in comments
    assert "block C" in comments

def test_conditional_jump_is_preserved():
    compiler = Compiler()

    prog = X86Program({
        "main": X86Block([
            JumpIf("e", "block_b"),
            Jump("block_c"),
        ]),
        "block_b": X86Block([
            Comment("conditional destination"),
        ]),
        "block_c": X86Block([
            Comment("unconditional destination"),
        ]),
    })

    result = compiler.fallthrough_opt_program(prog)

    main_block = result.get_block("main")

    ### conditional must remain
    assert any(
        isinstance(instr, JumpIf)
        and instr.label == "block_b"
        for instr in main_block.instrs
    )

    ###should be removed
    assert not any(
        isinstance(instr, Jump)
        and instr.label == "block_c"
        for instr in main_block.instrs
    )

    ## block_c should be merged
    assert "block_c" not in result.bodies

    #block_b must remain 
    assert "block_b" in result.bodies


def test_cycle_does_not_merge_into_itself():
    compiler = Compiler()

    prog = X86Program({
        "main": X86Block([
            Comment("block A"),
            Jump("block_b"),
        ]),
        "block_b": X86Block([
            Comment("block B"),
            Jump("main"),
        ]),
    })

    result = compiler.fallthrough_opt_program(prog)

    ###entry block must remain
    assert "main" in result.bodies

    ##no duplications or lost
    assert "block_b" not in result.bodies

    main_block = result.get_block("main")

    ###the jump back to main must remain
    assert any(
        isinstance(instr, Jump) and instr.label == "main"
        for instr in main_block.instrs
    )

    comments = [
        instr.text
        for instr in main_block.instrs
        if isinstance(instr, Comment)
    ]

    assert "block A" in comments
    assert "block B" in comments
