# SPDX-License-Identifier: GPL-3.0-or-later
"""The machine side of code generation, as tables: what each emitted
instruction does to the operand stack, and which instructions an
operator becomes.  The opcodes themselves are BytePhys.h's (bcpasm reads
them there); a new instruction gets its stack effect here."""

# operand stack effect of each emitted instruction (call and enter are
# worked out from the method)
EFFECT = {"push": 1, "dup": 1, "drop": -1, "swap": 0, "over": 1,
          "add": -1, "sub": -1, "eq": -1, "lt": -1, "jmp": 0, "jz": -1,
          "jnz": -1, "ret": 0, "halt0": 0, "halt1": 0, "getf": 0,
          "setf": -2, "copy": -2, "empty": -1, "between": -1, "onein": 0,
          "getm": 0, "setm": -2, "loadl": 1, "storel": -1, "new": -1,
          "getel": -1, "setel": -2, "mul": -1, "div": -1, "mod": -1,
          "bind": 0, "cast": 0, "getr": 0, "setr": -2, "addr": -1,
          "refl": 1, "fit": 0, "sadd": -1, "ssub": -1, "smul": -1,
          "sdiv": -1, "smod": -1, "slt": -1}

# arithmetic: the operator -> its instruction, unsigned (saturating
# + -) and, when the result is an Int, the signed one (BytePhys.h 'EXT')
ARITHMETIC = {"+": "add", "-": "sub", "*": "mul", "/": "div", "%": "mod"}
SIGNED = {"+": "sadd", "-": "ssub", "*": "smul", "/": "sdiv", "%": "smod"}

# comparisons, from the two the machine has (eq; lt or Int's slt):
# op -> (swap the operands first, the test, negate its flag)
#   a > b is b < a; a <= b is !(b < a); a >= b is !(a < b)
CMP = {"==": (False, "eq", False),
       "!=": (False, "eq", True),
       "<": (False, "lt", False),
       ">": (True, "lt", False),
       "<=": (True, "lt", True),
       ">=": (False, "lt", True)}

# random.NAME(args) whose code is one instruction after the arguments
# (oddsOf is worked out: Gen.call)
RANDOM = {"between": "between", "oneIn": "onein"}
