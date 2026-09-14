import discord
from discord import app_commands
from discord.ui import View, Select
import os
import io
import time
import aiohttp

intents = discord.Intents.default()
intents.message_content = True
client = discord.Client(intents=intents)
tree = app_commands.CommandTree(client)

VERSION = "3.0.0"

# ─── OBFUSCATOR (ported from LuaObfuscator v18) ───────────────────────────────

import math
import random

class LuaObfuscator:
    def __init__(self, cfg=None):
        cfg = cfg or {}
        self.cfg = {
            'junkDensity':  cfg.get('junkDensity', 'med'),
            'strLayers':    int(cfg.get('strLayers', 4)),
            'mbaDepth':     int(cfg.get('mbaDepth', 3)),
            'constShuffle': cfg.get('constShuffle', True),
            'opEncrypt':    cfg.get('opEncrypt', True),
            'deadCode':     cfg.get('deadCode', True),
        }
        self._vc = 0
        self._seed = 0

    # ── RNG ──────────────────────────────────────────────────────────────────
    def _setSeed(self, seed):
        self._seed = seed & 0xFFFFFFFF

    def _nextRand(self):
        x = self._seed
        x ^= (x << 13) & 0xFFFFFFFF
        x = (x >> 17) & 0xFFFFFFFF
        x ^= (x << 5) & 0xFFFFFFFF
        self._seed = x & 0xFFFFFFFF
        return x / 4294967296.0

    def _rand(self, lo, hi):
        return int(self._nextRand() * (hi - lo + 1)) + lo

    def _shuffle(self, arr):
        a = list(arr)
        for i in range(len(a)-1, 0, -1):
            j = int(self._nextRand() * (i+1))
            a[i], a[j] = a[j], a[i]
        return a

    # ── VARIABLE NAMING ───────────────────────────────────────────────────────
    def _gv(self):
        self._vc += 1
        pool = ['l','I','1','O','0','o','L','i','Q','q','X','x','Z','z','II','lI','Il']
        s = '__'
        for _ in range(32):
            s += pool[int(self._nextRand() * len(pool))]
        return s + '_' + format(self._vc, 'x')

    # ── MATH ──────────────────────────────────────────────────────────────────
    def _modInv(self, a, m):
        a = ((a % m) + m) % m
        for x in range(1, m):
            if (a * x) % m == 1:
                return x
        return 1

    def _fnv1a(self, s):
        h = 0x811c9dc5
        for c in s:
            h ^= ord(c)
            h = (h * 0x01000193) & 0xFFFFFFFF
        return h

    # ── MBA ───────────────────────────────────────────────────────────────────
    def _mbaExpr(self, value, depth):
        if depth <= 0:
            return str(value)
        r1 = self._rand(1, 127)
        r2 = self._rand(1, 127)
        variant = self._rand(0, 6)
        value = value & 0x7FFFFFFF
        if variant == 0:
            xr = (value ^ r1) & 0x7FFFFFFF
            return f'({self._mbaExpr(xr, depth-1)} ~ {r1})'
        elif variant == 1:
            added = (value + r1) & 0x7FFFFFFF
            return f'({self._mbaExpr(added, depth-1)} - {r1})'
        elif variant == 2:
            return f'({self._mbaExpr((value*2)&0x7FFFFFFF, depth-1)} - {self._mbaExpr(value, depth-1)})'
        elif variant == 3:
            return f'(({self._mbaExpr(value|r1, depth-1)} + {self._mbaExpr(value&r1, depth-1)}) - {r1})'
        elif variant == 4:
            step1 = ((value + r2) ^ r1) & 0x7FFFFFFF
            return f'(({self._mbaExpr(step1, depth-1)} ~ {r1}) - {r2})'
        elif variant == 5:
            return f'math.floor({self._mbaExpr((value*5)&0x7FFFFFFF, depth-1)} / 5)'
        else:
            return f'({self._mbaExpr((value+r1+r2)&0x7FFFFFFF, depth-1)} - {r1} - {r2})'

    def _mba(self, value, depth):
        depth = depth or 1
        return self._mbaExpr(value & 0x7FFFFFFF, depth)

    # ── OPAQUE PREDICATES ─────────────────────────────────────────────────────
    def _opaquePredTrue(self):
        n = self._rand(2, 999)
        variants = [
            f'(function(n) return (n*(n+1)) % 2 == 0 end)({n})',
            f'(function(n) return (n*n + n) % 2 == 0 end)({n})',
            f'(function(n) local a=4*n*n+4*n+1; local b=(2*n+1)*(2*n+1); return a==b end)({n})',
            f'(function(n) return n + n == 2 * n end)({n})',
            f'(function(n) local s=0; for i=1,n do s=s+i end; return s == math.floor(n*(n+1)/2) end)({min(n,20)})',
        ]
        return variants[self._rand(0, len(variants)-1)]

    def _opaquePredFalse(self):
        n = self._rand(2, 999)
        variants = [
            f'(function(n) return (n*(n+1)) % 2 == 1 end)({n})',
            f'(function(n) return n*n < 0 end)({n})',
            f'(function(n) return n + 1 == n end)({n})',
            f'(function(n) return (n*n + n) % 2 == 1 end)({n})',
        ]
        return variants[self._rand(0, len(variants)-1)]

    # ── LFSR CHECKSUM ─────────────────────────────────────────────────────────
    def _lfsrChecksum(self, instrs):
        POLY = 0x80200003
        state = (0xACE1 ^ (len(instrs) & 0xFFFF)) & 0xFFFFFFFF
        for ins in instrs:
            for field in [ins['realOpCode'], ins['realA'], ins['realB']]:
                v = field & 0xFFFF
                for _ in range(16):
                    lsb = state & 1
                    state >>= 1
                    if lsb:
                        state ^= POLY
                    state = (state ^ (v & 1)) & 0xFFFFFFFF
                    v >>= 1
        return {'value': state, 'poly': POLY}

    # ── DEAD BLOCK ────────────────────────────────────────────────────────────
    def _deadBlock(self, vPool):
        templates = [
            lambda: f'if {self._opaquePredFalse()} then\n    local __d{self._rand(0,9999)} = {self._rand(1,999)} * {self._rand(1,999)}\n    while true do break end\nend\n',
            lambda: f'if {self._opaquePredFalse()} then error("unreachable") end\n',
            lambda: f'do local __x{self._rand(0,9999)} = {self._rand(1,9999)}; local __y{self._rand(0,9999)} = 0 end\n',
            lambda: f'if {self._opaquePredFalse()} then\n    for __q=1,{self._rand(2,10)} do end\nend\n',
        ]
        return templates[self._rand(0, len(templates)-1)]()

    # ── STRING ENCRYPTION ─────────────────────────────────────────────────────
    def _encryptStr(self, s, layers):
        byt = [ord(c) for c in s]
        for layer in layers:
            byt = [((b + layer['add1'] + idx) & 0xFF) for idx, b in enumerate(byt)]
            byt = [(b * layer['mul']) & 0xFF for b in byt]
            byt = [b ^ layer['xorKey'] for b in byt]
            byt = [(b + layer['add2']) & 0xFF for b in byt]
        if len(byt) > 1:
            seed = sum(l['add1'] + l['add2'] + l['mul'] + l['xorKey'] for l in layers)
            rng = seed
            perm = list(range(len(byt)))
            for i in range(len(byt)-1, 0, -1):
                rng = (rng * 1103515245 + 12345) & 0x7fffffff
                j = rng % (i+1)
                perm[i], perm[j] = perm[j], perm[i]
            mixed = [0]*len(byt)
            for i in range(len(byt)):
                mixed[i] = byt[perm[i]]
            byt = mixed
        return byt

    def _decryptLuaBody(self, vBytes, vStr, vIdx, vB, layers, bxorVar, charVar):
        seed = sum(l['add1'] + l['add2'] + l['mul'] + l['xorKey'] for l in layers)
        lines = []
        lines.append(f'    local {vStr} = ""\n')
        lines.append(f'    local __seed = {seed}\n')
        lines.append(f'    local __rng = __seed\n')
        lines.append(f'    local __n = #{vBytes}\n')
        lines.append(f'    local __perm = {{}}\n')
        lines.append(f'    for __i=1,__n do __perm[__i]=__i end\n')
        lines.append(f'    for __i=__n,2,-1 do\n')
        lines.append(f'        __rng = (__rng * 1103515245 + 12345) % 2147483648\n')
        lines.append(f'        local __j = __rng % __i + 1\n')
        lines.append(f'        __perm[__i], __perm[__j] = __perm[__j], __perm[__i]\n')
        lines.append(f'    end\n')
        lines.append(f'    local __temp = {{}}\n')
        lines.append(f'    for __i=1,__n do __temp[__i] = {vBytes}[__i] end\n')
        lines.append(f'    local __orig = {{}}\n')
        lines.append(f'    for __i=1,__n do __orig[__perm[__i]] = __temp[__i] end\n')
        lines.append(f'    for __i=1,__n do {vBytes}[__i] = __orig[__i] end\n')
        lines.append(f'    for {vIdx} = 1, __n do\n')
        lines.append(f'        local {vB} = {vBytes}[{vIdx}]\n')
        for L in range(len(layers)-1, -1, -1):
            l = layers[L]
            lines.append(f'        {vB} = ({vB} - {l["add2"]}) % 256\n')
            lines.append(f'        {vB} = {bxorVar}({vB}, {l["xorKey"]}) % 256\n')
            lines.append(f'        {vB} = ({vB} * {l["invMul"]}) % 256\n')
            lines.append(f'        {vB} = ({vB} - {l["add1"]} - ({vIdx}-1)) % 256\n')
        lines.append(f'        if {vB} < 0 then {vB} = {vB} + 256 end\n')
        lines.append(f'        {vStr} = {vStr} .. {charVar}({vB})\n')
        lines.append(f'    end\n')
        lines.append(f'    return {vStr}\n')
        return ''.join(lines)

    # ── TOKENIZER ─────────────────────────────────────────────────────────────
    def _tokenize(self, code):
        tokens = []
        i = 0
        L = len(code)
        KEYWORDS = {'and','break','do','else','elseif','end','false','for',
                    'function','goto','if','in','local','nil','not','or',
                    'repeat','return','then','true','until','while'}
        while i < L:
            if code[i].isspace():
                i += 1
                continue
            if code[i:i+4] == '--[[':
                i += 4
                while i < L and code[i:i+2] != ']]':
                    i += 1
                i += 2
                continue
            if code[i:i+2] == '--':
                while i < L and code[i] != '\n':
                    i += 1
                continue
            if code[i:i+2] == '[[':
                i += 2
                s = ''
                while i < L and code[i:i+2] != ']]':
                    s += code[i]
                    i += 1
                i += 2
                tokens.append({'type':'STRING','val':s})
                continue
            if code[i] in ('"', "'"):
                q = code[i]
                s = ''
                i += 1
                while i < L and code[i] != q:
                    if code[i] == '\\':
                        s += code[i]
                        i += 1
                    if i < L:
                        s += code[i]
                        i += 1
                i += 1
                tokens.append({'type':'STRING','val':s})
                continue
            if code[i].isdigit() or (code[i] == '.' and i+1 < L and code[i+1].isdigit()):
                s = ''
                if code[i:i+2] in ('0x','0X'):
                    s += code[i:i+2]
                    i += 2
                    while i < L and (code[i] in '0123456789abcdefABCDEF'):
                        s += code[i]
                        i += 1
                else:
                    while i < L and (code[i].isdigit() or code[i] == '.'):
                        s += code[i]
                        i += 1
                    if i < L and code[i] in ('e','E'):
                        s += code[i]
                        i += 1
                        if i < L and code[i] in ('+','-'):
                            s += code[i]
                            i += 1
                        while i < L and code[i].isdigit():
                            s += code[i]
                            i += 1
                tokens.append({'type':'NUMBER','val':s})
                continue
            if code[i].isalpha() or code[i] == '_':
                s = ''
                while i < L and (code[i].isalnum() or code[i] == '_'):
                    s += code[i]
                    i += 1
                tokens.append({'type':'KW' if s in KEYWORDS else 'IDENT','val':s})
                continue
            two = code[i:i+2]
            if two in ('==','~=','<=','>=','..','::'):
                tokens.append({'type':'SYM','val':two})
                i += 2
                continue
            tokens.append({'type':'SYM','val':code[i]})
            i += 1
        return tokens

    # ── COMPILER ──────────────────────────────────────────────────────────────
    def _compile(self, src):
        tokens = self._tokenize(src)
        consts = []
        instrs = []

        def getK(v):
            try:
                x = consts.index(v)
            except ValueError:
                consts.append(v)
                x = len(consts) - 1
            return x

        idx = [0]

        def peek(off=0):
            return tokens[idx[0]+off] if idx[0]+off < len(tokens) else None

        def eat():
            t = tokens[idx[0]]
            idx[0] += 1
            return t

        def parseArgs():
            count = [0]
            while idx[0] < len(tokens) and peek() and peek()['val'] != ')':
                t = peek()
                if t['type'] == 'STRING':
                    instrs.append({'op':'LOADK','a':getK(t['val'])}); eat(); count[0] += 1
                elif t['type'] == 'NUMBER':
                    instrs.append({'op':'LOADK','a':getK(t['val'])}); eat(); count[0] += 1
                elif t['type'] == 'KW' and t['val'] == 'true':
                    instrs.append({'op':'LOADBOOL','a':1}); eat(); count[0] += 1
                elif t['type'] == 'KW' and t['val'] == 'false':
                    instrs.append({'op':'LOADBOOL','a':0}); eat(); count[0] += 1
                elif t['type'] == 'KW' and t['val'] == 'nil':
                    instrs.append({'op':'LOADNIL','a':0}); eat(); count[0] += 1
                elif t['type'] == 'IDENT' and peek(1) and peek(1)['val'] == '(':
                    n = eat()['val']
                    instrs.append({'op':'GETGLOBAL','a':getK(n)})
                    eat()
                    sub = parseArgs()
                    instrs.append({'op':'CALL','a':sub})
                    count[0] += 1
                elif t['type'] == 'IDENT':
                    instrs.append({'op':'GETLOCAL','a':getK(t['val'])}); eat(); count[0] += 1
                else:
                    eat()
                if idx[0] < len(tokens) and peek() and peek()['val'] == ',':
                    eat()
            if idx[0] < len(tokens) and peek() and peek()['val'] == ')':
                eat()
            return count[0]

        while idx[0] < len(tokens):
            t = peek()
            if not t:
                break
            if t['type'] == 'KW' and t['val'] == 'local':
                eat()
                if not peek() or peek()['type'] != 'IDENT':
                    continue
                name = eat()['val']
                if not peek() or peek()['val'] != '=':
                    instrs.append({'op':'LOADNIL','a':0})
                    instrs.append({'op':'SETLOCAL','a':getK(name)})
                    continue
                eat()
                if not peek():
                    continue
                v = peek()
                if v['type'] in ('STRING','NUMBER'):
                    instrs.append({'op':'LOADK','a':getK(v['val'])}); eat()
                    instrs.append({'op':'SETLOCAL','a':getK(name)})
                elif v['type'] == 'KW' and v['val'] == 'nil':
                    eat(); instrs.append({'op':'LOADNIL','a':0}); instrs.append({'op':'SETLOCAL','a':getK(name)})
                elif v['type'] == 'KW' and v['val'] in ('true','false'):
                    instrs.append({'op':'LOADBOOL','a':1 if v['val']=='true' else 0}); eat()
                    instrs.append({'op':'SETLOCAL','a':getK(name)})
                elif v['type'] == 'IDENT' and peek(1) and peek(1)['val'] == '(':
                    fn = eat()['val']
                    instrs.append({'op':'GETGLOBAL','a':getK(fn)})
                    eat()
                    n = parseArgs()
                    instrs.append({'op':'CALL','a':n})
                    instrs.append({'op':'SETLOCAL','a':getK(name)})
                elif v['type'] == 'IDENT' and peek(1) and peek(1)['val'] == '.':
                    tbl = eat()['val']; eat(); fn = eat()['val']
                    instrs.append({'op':'GETTABLE','a':getK(tbl),'b':getK(fn)})
                    if peek() and peek()['val'] == '(':
                        eat(); n = parseArgs(); instrs.append({'op':'CALL','a':n})
                    instrs.append({'op':'SETLOCAL','a':getK(name)})
                else:
                    eat()
            elif (t['type']=='IDENT' and peek(1) and peek(1)['val']=='.' and
                  peek(2) and peek(2)['type']=='IDENT' and peek(3) and peek(3)['val']=='('):
                tbl = eat()['val']; eat(); fn = eat()['val']
                instrs.append({'op':'GETTABLE','a':getK(tbl),'b':getK(fn)})
                eat(); n = parseArgs(); instrs.append({'op':'CALL','a':n})
            elif t['type'] == 'IDENT' and peek(1) and peek(1)['val'] == '(':
                fn = eat()['val']
                instrs.append({'op':'GETGLOBAL','a':getK(fn)})
                eat(); n = parseArgs(); instrs.append({'op':'CALL','a':n})
            else:
                eat()

        instrs.append({'op':'RETURN','a':0})
        return consts, instrs

    def _fuseInstrs(self, instrs):
        out = []
        i = 0
        while i < len(instrs):
            if (i+1 < len(instrs) and
                instrs[i]['op'] == 'GETGLOBAL' and instrs[i+1]['op'] == 'CALL'):
                out.append({'op':'GETCALL','a':instrs[i]['a'],'b':instrs[i+1]['a']})
                i += 2
            elif (i+1 < len(instrs) and
                  instrs[i]['op'] == 'LOADK' and instrs[i+1]['op'] == 'SETLOCAL'):
                out.append({'op':'LOADSET','a':instrs[i]['a'],'b':instrs[i+1]['a']})
                i += 2
            else:
                out.append(instrs[i])
                i += 1
        return out

    # ── MAIN OBFUSCATE ────────────────────────────────────────────────────────
    def obfuscate(self, src):
        import time as _time
        base_seed = (self._fnv1a(src) ^ int(_time.time()*1000)) & 0xFFFFFFFF
        self._setSeed(base_seed)
        self._vc = 0
        cfg = self.cfg

        junkDensity    = cfg['junkDensity']
        strLayersCount = cfg['strLayers']
        mbaDepth       = cfg['mbaDepth']
        constShuffle   = cfg['constShuffle']
        opEncrypt      = cfg['opEncrypt']
        useDeadCode    = cfg['deadCode']

        isLow     = junkDensity == 'low'
        isMed     = junkDensity == 'med'
        isHigh    = junkDensity == 'high'
        isExtreme = junkDensity == 'extreme'

        useMBA       = not isLow
        useJunk      = not isLow
        junkRate     = 0 if isLow else (0.3 if isMed else (0.7 if isHigh else 1.2))
        useCFG       = isHigh or isExtreme
        useSelfMod   = isHigh or isExtreme
        useIntegrity = isHigh or isExtreme
        useAntiDebug = isHigh or isExtreme
        useShuffle   = constShuffle
        useOpEncrypt = opEncrypt
        effectiveMBA = mbaDepth if useMBA else 0

        CONST_OFFSET_MUL = 7 if useShuffle else 0
        CONST_OFFSET_ADD = 13 if useShuffle else 0

        consts, instrs = self._compile(src)
        instrs = self._fuseInstrs(instrs)

        OP_NAMES = ['GETGLOBAL','LOADK','CALL','RETURN','SETLOCAL',
                    'GETLOCAL','GETTABLE','LOADBOOL','LOADNIL',
                    'GETCALL','LOADSET',
                    'J1','J2','J3','J4','J5','J6','J7','J8','J9','J10','J11','J12']
        JUNK_OPS = [n for n in OP_NAMES if n.startswith('J')]

        used_ids = set()
        opMap = {}
        for op in OP_NAMES:
            while True:
                id_ = self._rand(10000, 90000)
                if id_ not in used_ids:
                    break
            used_ids.add(id_)
            opMap[op] = id_

        mulCandidates = [3,5,7,9,11,13,15,17,19,21,23,25,27,29,31,33]
        strLayers = []
        for _ in range(strLayersCount):
            mul = mulCandidates[int(self._nextRand() * len(mulCandidates))]
            strLayers.append({
                'add1': self._rand(10,255),
                'add2': self._rand(5,250),
                'mul': mul,
                'invMul': self._modInv(mul, 256),
                'xorKey': self._rand(1,255),
            })

        outerK1 = self._rand(1,10)
        outerK2 = self._rand(1,20)
        outerK3 = self._rand(100,800)
        innerK1 = self._rand(1,15)
        innerK2 = self._rand(50,300)

        encConsts = [{'origIdx':i,'val':c,'enc':self._encryptStr(str(c),strLayers)} for i,c in enumerate(consts)]
        if useShuffle:
            encConsts = self._shuffle(encConsts)
        constRemap = {ec['origIdx']:si for si,ec in enumerate(encConsts)}

        def isConstField(op, field):
            if op in ('LOADK','GETGLOBAL','SETLOCAL','GETLOCAL'):
                return field == 'a'
            if op == 'GETTABLE':
                return field in ('a','b')
            if op in ('GETCALL','LOADSET'):
                return field in ('a','b')
            return False

        finalInstrs = []
        for ins in instrs:
            a = ins.get('a', 0)
            b = ins.get('b', 0)
            if useShuffle:
                if isConstField(ins['op'],'a') and a in constRemap:
                    a = constRemap[a]
                if isConstField(ins['op'],'b') and b in constRemap:
                    b = constRemap[b]
            pc = len(finalInstrs) + 1
            realOp = opMap[ins['op']]
            opCode = realOp
            if useOpEncrypt:
                innerEnc = realOp + innerK1*pc + innerK2
                opCode = innerEnc + outerK1*pc*pc + outerK2*pc + outerK3
            if useShuffle:
                if isConstField(ins['op'],'a'):
                    a = a + pc*CONST_OFFSET_MUL + CONST_OFFSET_ADD
                if isConstField(ins['op'],'b'):
                    b = b + pc*CONST_OFFSET_MUL + CONST_OFFSET_ADD
            depth = effectiveMBA
            opVal = self._mba(opCode, depth) if useMBA else str(opCode)
            aVal  = self._mba(a, depth)      if useMBA else str(a)
            bVal  = self._mba(b, depth)      if useMBA else str(b)
            finalInstrs.append({
                'op':opVal,'a':aVal,'b':bVal,
                'realOpCode':opCode,'realA':a,'realB':b,'origOp':ins['op']
            })
            junkCount = (int(junkRate) + (1 if random.random()<0.5 else 0)) if isExtreme else (1 if (useJunk and random.random()<junkRate) else 0)
            for _ in range(junkCount):
                jop  = JUNK_OPS[self._rand(0, len(JUNK_OPS)-1)]
                jpc  = len(finalInstrs) + 1
                jReal = opMap[jop]
                jEnc = jReal
                if useOpEncrypt:
                    jInner = jReal + innerK1*jpc + innerK2
                    jEnc = jInner + outerK1*jpc*jpc + outerK2*jpc + outerK3
                jRandA = self._rand(0,9999)
                jRandB = self._rand(0,9999)
                jOpVal = self._mba(jEnc,  depth) if useMBA else str(jEnc)
                jAVal  = self._mba(jRandA,depth) if useMBA else str(jRandA)
                jBVal  = self._mba(jRandB,depth) if useMBA else str(jRandB)
                finalInstrs.append({
                    'op':jOpVal,'a':jAVal,'b':jBVal,
                    'realOpCode':jEnc,'realA':jRandA,'realB':jRandB,
                    'origOp':jop,'isJunk':True
                })

        lfsrResult = self._lfsrChecksum(finalInstrs)

        vNames = ['env','consts','decFn','constCache','getConst','instrs','stack','top','pc',
                  'inst','realOp','midOp','disp','loop','idx','b','s','cnt','args','fn',
                  'res','locls','jv','bxor','unpack','clock','start_time','print','string_char',
                  'state','lfsr_state','lfsr_ok','current_pc','anti_debug_flag','ok','rets']
        V = {n: self._gv() for n in vNames}

        deadVarPool = [self._gv() for _ in range(8)]
        outParts = []

        outParts.append(f'local {V["bxor"]} = (bit and bit.bxor) or function(a,b) local r=0; for i=0,31 do local p=2^i; if (a%(p*2)>=p)~=(b%(p*2)>=p) then r=r+p end end; return r end\n')
        outParts.append(f'local {V["unpack"]} = table.unpack or unpack\n')
        outParts.append(f'local {V["env"]} = getfenv and getfenv() or _ENV\n')
        outParts.append(f'local {V["print"]} = {V["env"]}.print or print\n')
        outParts.append(f'local {V["string_char"]} = ({V["env"]}.string and {V["env"]}.string.char) or string.char\n')
        outParts.append(f'local {V["clock"]} = os.clock or function() return 0 end\n')

        if useAntiDebug:
            outParts.append(f'local {V["anti_debug_flag"]} = false\n')
            outParts.append(f'if debug and debug.gethook then\n')
            outParts.append(f'    local ok, hook = pcall(debug.gethook)\n')
            outParts.append(f'    if ok and hook ~= nil then {V["anti_debug_flag"]} = true end\nend\n')
            outParts.append(f'if debug and debug.sethook then\n    pcall(debug.sethook, function() end, "", 1000000)\nend\n')
            outParts.append(f'if {V["anti_debug_flag"]} then\n    {V["print"]} = function() end\n    {V["env"]} = {{}}\nend\n\n')

        outParts.append(f'local function {V["decFn"]}({V["consts"]})\n')
        outParts.append(self._decryptLuaBody(V["consts"],V["s"],V["idx"],V["b"],strLayers,V["bxor"],V["string_char"]))
        outParts.append(f'end\n\n')

        outParts.append(f'local {V["consts"]} = {{\n')
        for ec in encConsts:
            outParts.append(f'    {{{",".join(str(x) for x in ec["enc"])}}},\n')
        outParts.append(f'}}\n\n')

        outParts.append(f'local {V["constCache"]} = {{}}\n')
        outParts.append(f'local function {V["getConst"]}(idx)\n')
        outParts.append(f'    if {V["constCache"]}[idx] == nil then\n')
        outParts.append(f'        {V["constCache"]}[idx] = {V["decFn"]}({V["consts"]}[idx+1])\n')
        outParts.append(f'    end\n')
        outParts.append(f'    return {V["constCache"]}[idx]\nend\n\n')

        outParts.append(f'local {V["instrs"]} = {{\n')
        for ins in finalInstrs:
            outParts.append(f'    {{{ins["op"]}, {ins["a"]}, {ins["b"]}}},\n')
        outParts.append(f'}}\n\n')

        if useIntegrity:
            poly = lfsrResult['poly']
            expected = lfsrResult['value']
            outParts.append(f'local {V["lfsr_state"]} = {self._mba(0xACE1^(len(finalInstrs)&0xFFFF), effectiveMBA or 1)}\n')
            outParts.append(f'local {V["lfsr_ok"]} = true\n')
            outParts.append(f'for __ii=1,#{V["instrs"]} do\n    for __fi=1,3 do\n        local __v = {V["instrs"]}[__ii][__fi] % 65536\n        for __bi=0,15 do\n            local __lsb = {V["lfsr_state"]} % 2\n            {V["lfsr_state"]} = math.floor({V["lfsr_state"]} / 2)\n            if __lsb == 1 then {V["lfsr_state"]} = {V["bxor"]}({V["lfsr_state"]}, {poly}) end\n            {V["lfsr_state"]} = {V["bxor"]}({V["lfsr_state"]}, __v % 2)\n            __v = math.floor(__v / 2)\n        end\n    end\nend\n')
            outParts.append(f'if {V["lfsr_state"]} ~= {expected} then\n    {V["lfsr_ok"]} = false\nend\n\n')

        outParts.append(f'local {V["stack"]} = {{}}\n')
        outParts.append(f'local {V["top"]}   = 0\n')
        outParts.append(f'local {V["locls"]} = {{}}\n')
        outParts.append(f'local {V["loop"]}  = {V["lfsr_ok"] if useIntegrity else "true"}\n')
        outParts.append(f'local {V["pc"]}    = 0\n')
        outParts.append(f'local {V["current_pc"]} = 0\n')
        outParts.append(f'local {V["start_time"]} = {V["clock"]}()\n\n')

        def decodeConst(field):
            if useShuffle:
                return f'({V["inst"]}[{field}] - {V["current_pc"]}*{CONST_OFFSET_MUL} - {CONST_OFFSET_ADD})'
            return f'{V["inst"]}[{field}]'

        dispBuilder = self._gv()
        outParts.append(f'local {V["disp"]} = {{}}\n')
        outParts.append(f'local function {dispBuilder}(tbl, key, fn) tbl[key] = fn end\n\n')

        def reg(opName, body, selfModTarget=None):
            parts = []
            parts.append(f'{dispBuilder}({V["disp"]}, {opMap[opName]}, (function()\n')
            parts.append(f'    local __op_id = {opMap[opName]}\n')
            parts.append(f'    return function({V["inst"]})\n')
            parts.append(body)
            if useSelfMod and selfModTarget:
                parts.append(f'        {V["inst"]}[1] = {opMap[selfModTarget]}\n')
            parts.append(f'    end\nend)())\n')
            return ''.join(parts)

        outParts.append(reg('GETGLOBAL',
            f'        local __k = {V["getConst"]}({decodeConst(2)})\n'
            f'        {V["top"]}={V["top"]}+1; {V["stack"]}[{V["top"]}]={V["env"]}[__k]\n','J1'))
        outParts.append(reg('LOADK',
            f'        local __k = {V["getConst"]}({decodeConst(2)})\n'
            f'        {V["top"]}={V["top"]}+1; {V["stack"]}[{V["top"]}]=__k\n','J2'))
        outParts.append(reg('LOADBOOL',
            f'        {V["top"]}={V["top"]}+1; {V["stack"]}[{V["top"]}]=({V["inst"]}[2]==1)\n','J3'))
        outParts.append(reg('LOADNIL',
            f'        {V["top"]}={V["top"]}+1; {V["stack"]}[{V["top"]}]=nil\n','J4'))
        outParts.append(reg('SETLOCAL',
            f'        local __k = {V["getConst"]}({decodeConst(2)})\n'
            f'        {V["locls"]}[__k]={V["stack"]}[{V["top"]}]; {V["top"]}={V["top"]}-1\n','J5'))
        outParts.append(reg('GETLOCAL',
            f'        local __k = {V["getConst"]}({decodeConst(2)})\n'
            f'        {V["top"]}={V["top"]}+1; {V["stack"]}[{V["top"]}]={V["locls"]}[__k]\n','J6'))
        outParts.append(reg('GETTABLE',
            f'        local __tbl = {V["env"]}[{V["getConst"]}({decodeConst(2)})]\n'
            f'        local __key = {V["getConst"]}({decodeConst(3)})\n'
            f'        if __tbl ~= nil then\n'
            f'            {V["top"]}={V["top"]}+1; {V["stack"]}[{V["top"]}]=__tbl[__key]\n'
            f'        else\n'
            f'            {V["top"]}={V["top"]}+1; {V["stack"]}[{V["top"]}]=nil\n'
            f'        end\n','J7'))
        outParts.append(reg('CALL',
            f'        local {V["cnt"]}={V["inst"]}[2]\n'
            f'        local {V["args"]}={{}}\n'
            f'        for __i={V["cnt"]},1,-1 do\n'
            f'            {V["args"]}[__i]={V["stack"]}[{V["top"]}]; {V["top"]}={V["top"]}-1\n'
            f'        end\n'
            f'        local {V["fn"]}={V["stack"]}[{V["top"]}]; {V["top"]}={V["top"]}-1\n'
            f'        if {V["fn"]} == nil then return end\n'
            f'        local {V["rets"]} = {{{V["fn"]}({V["unpack"]}({V["args"]}, 1, {V["cnt"]}))}}\n'
            f'        for __i=1,#{V["rets"]} do\n'
            f'            {V["top"]}={V["top"]}+1; {V["stack"]}[{V["top"]}]={V["rets"]}[__i]\n'
            f'        end\n','J8'))
        outParts.append(f'{dispBuilder}({V["disp"]}, {opMap["RETURN"]}, function() {V["loop"]}=false end)\n')
        outParts.append(reg('GETCALL',
            f'        local {V["fn"]} = {V["env"]}[{V["getConst"]}({decodeConst(2)})]\n'
            f'        if {V["fn"]} == nil then return end\n'
            f'        local {V["cnt"]} = {V["inst"]}[3]\n'
            f'        local {V["args"]} = {{}}\n'
            f'        for __i={V["cnt"]},1,-1 do\n'
            f'            {V["args"]}[__i] = {V["stack"]}[{V["top"]}]; {V["top"]} = {V["top"]} - 1\n'
            f'        end\n'
            f'        local {V["rets"]} = {{{V["fn"]}({V["unpack"]}({V["args"]}, 1, {V["cnt"]}))}}\n'
            f'        for __i=1,#{V["rets"]} do\n'
            f'            {V["top"]} = {V["top"]} + 1; {V["stack"]}[{V["top"]}] = {V["rets"]}[__i]\n'
            f'        end\n','J9'))
        outParts.append(reg('LOADSET',
            f'        local __val = {V["getConst"]}({decodeConst(2)})\n'
            f'        local __key = {V["getConst"]}({decodeConst(3)})\n'
            f'        {V["locls"]}[__key] = __val\n'))

        for ji, jop in enumerate(JUNK_OPS):
            outParts.append(f'{dispBuilder}({V["disp"]}, {opMap[jop]}, function({V["inst"]}) local {V["jv"]}={V["inst"]}[2]*({ji+2}); {V["jv"]}={V["jv"]}/({ji+2}) end)\n')
        outParts.append('\n')

        if useDeadCode:
            blockCount = 6 if isExtreme else (4 if isHigh else 2)
            for _ in range(blockCount):
                outParts.append(self._deadBlock(deadVarPool))
            outParts.append('\n')

        if not useCFG:
            outParts.append(f'while {V["loop"]} do\n')
            outParts.append(f'    {V["pc"]} = {V["pc"]} + 1\n')
            outParts.append(f'    if {V["pc"]} > #{V["instrs"]} then {V["loop"]} = false; break end\n')
            outParts.append(f'    local {V["inst"]} = {V["instrs"]}[{V["pc"]}]\n')
            outParts.append(f'    {V["current_pc"]} = {V["pc"]}\n')
            if useOpEncrypt:
                outParts.append(f'    local {V["midOp"]} = ({V["inst"]}[1]-{outerK3})-{outerK1}*{V["pc"]}*{V["pc"]}-{outerK2}*{V["pc"]}\n')
                outParts.append(f'    local {V["realOp"]} = ({V["midOp"]} - {innerK2}) - {innerK1} * {V["pc"]}\n')
            else:
                outParts.append(f'    local {V["realOp"]} = {V["inst"]}[1]\n')
            outParts.append(f'    local __handler = {V["disp"]}[{V["realOp"]}]\n')
            outParts.append(f'    if __handler then __handler({V["inst"]}) end\nend\n')
        else:
            blockSize = 1 if isExtreme else self._rand(2,3)
            blocks = []
            i = 0
            while i < len(finalInstrs):
                blocks.append(finalInstrs[i:i+blockSize])
                i += blockSize
            stateSet = set()
            stateIds = []
            for _ in blocks:
                while True:
                    sid = self._rand(10000,99999)
                    if sid not in stateSet:
                        break
                stateSet.add(sid)
                stateIds.append(sid)
            outParts.append(f'local {V["state"]} = {stateIds[0]}\n')
            outParts.append(f'while {V["loop"]} do\n')
            outParts.append(f'    if {V["clock"]}() - {V["start_time"]} > 60 then {V["loop"]} = false end\n')
            for bi, block in enumerate(blocks):
                sid = stateIds[bi]
                nextSid = 0 if bi == len(blocks)-1 else stateIds[bi+1]
                outParts.append(f'    if {V["state"]} == {sid} then\n')
                if useDeadCode and isExtreme and self._rand(0,1):
                    db = self._deadBlock(deadVarPool)
                    outParts.append('\n'.join('        '+l for l in db.split('\n')) + '\n')
                for ii, _ in enumerate(block):
                    pc = bi*blockSize + ii + 1
                    outParts.append(f'        {V["current_pc"]} = {pc}\n')
                    outParts.append(f'        local {V["inst"]} = {V["instrs"]}[{pc}]\n')
                    if useOpEncrypt:
                        outParts.append(f'        local {V["midOp"]} = ({V["inst"]}[1]-{outerK3})-{outerK1}*{pc}*{pc}-{outerK2}*{pc}\n')
                        outParts.append(f'        local {V["realOp"]} = ({V["midOp"]} - {innerK2}) - {innerK1} * {pc}\n')
                    else:
                        outParts.append(f'        local {V["realOp"]} = {V["inst"]}[1]\n')
                    outParts.append(f'        local __handler = {V["disp"]}[{V["realOp"]}]\n')
                    outParts.append(f'        if __handler then __handler({V["inst"]}) end\n')
                opPred = self._opaquePredTrue()
                if bi < len(blocks)-1:
                    outParts.append(f'        if {opPred} then {V["state"]} = {nextSid} end\n')
                else:
                    outParts.append(f'        if {opPred} then {V["loop"]} = false end\n')
                outParts.append(f'    end\n')
            outParts.append('end\n')

        code = ''.join(outParts)

        score = 5.5
        if useMBA:       score += effectiveMBA * 0.4
        if useIntegrity: score += 0.8
        if useDeadCode:  score += 0.5
        if useCFG:       score += 0.4
        if useSelfMod:   score += 0.2
        if useOpEncrypt: score += 0.3
        if strLayersCount >= 8: score += 0.2
        score = min(score, 9.8)

        return {
            'code': code,
            'stats': {
                'srcSize':    len(src),
                'outSize':    len(code),
                'instrCount': len(finalInstrs),
                'constCount': len(consts),
                'layers':     strLayersCount + (1 if useOpEncrypt else 0) + (1 if useShuffle else 0),
                'mbaDepth':   effectiveMBA,
                'score':      f'{score:.1f}',
            }
        }


# ─── DISCORD BOT ──────────────────────────────────────────────────────────────

JUNK_CHOICES = [
    app_commands.Choice(name="Low — быстро, минимум мусора", value="low"),
    app_commands.Choice(name="Medium — баланс (рекомендуется)", value="med"),
    app_commands.Choice(name="High — тяжело, CFG + anti-debug", value="high"),
    app_commands.Choice(name="Extreme — максимум, очень медленно", value="extreme"),
]

LAYER_CHOICES = [
    app_commands.Choice(name="2 слоя", value="2"),
    app_commands.Choice(name="4 слоя (рекомендуется)", value="4"),
    app_commands.Choice(name="6 слоёв", value="6"),
    app_commands.Choice(name="8 слоёв", value="8"),
    app_commands.Choice(name="12 слоёв — жёстко", value="12"),
]

MBA_CHOICES = [
    app_commands.Choice(name="1 — быстро", value="1"),
    app_commands.Choice(name="2", value="2"),
    app_commands.Choice(name="3 — рекомендуется", value="3"),
    app_commands.Choice(name="4 — медленно", value="4"),
]


def score_bar(score_str):
    score = float(score_str)
    filled = min(int(score * 10 / 10), 10)
    return '█' * filled + '░' * (10 - filled)


@tree.command(name="obfuscate", description="Обфусцировать Lua скрипт")
@app_commands.describe(
    file="Загрузить .lua или .txt файл",
    url="Или вставь raw URL на скрипт",
    junk_density="Плотность мусора",
    str_layers="Слои шифрования строк",
    mba_depth="Глубина MBA выражений",
    const_shuffle="Перемешать константы",
    op_encrypt="Шифровать опкоды",
    dead_code="Добавить мёртвый код",
)
@app_commands.choices(
    junk_density=JUNK_CHOICES,
    str_layers=LAYER_CHOICES,
    mba_depth=MBA_CHOICES,
)
async def obfuscate_cmd(
    interaction: discord.Interaction,
    file: discord.Attachment = None,
    url: str = None,
    junk_density: app_commands.Choice[str] = None,
    str_layers: app_commands.Choice[str] = None,
    mba_depth: app_commands.Choice[str] = None,
    const_shuffle: bool = True,
    op_encrypt: bool = True,
    dead_code: bool = True,
):
    await interaction.response.defer(thinking=True)

    raw_code = None
    source_name = "input.lua"

    if file:
        if not (file.filename.endswith('.lua') or file.filename.endswith('.txt')):
            await interaction.followup.send("❌ Только `.lua` или `.txt` файлы.", ephemeral=True)
            return
        raw_code = (await file.read()).decode('utf-8', errors='replace')
        source_name = file.filename

    elif url:
        try:
            async with aiohttp.ClientSession() as session:
                async with session.get(url, timeout=aiohttp.ClientTimeout(total=10)) as r:
                    if r.status == 200:
                        raw_code = (await r.read()).decode('utf-8', errors='replace')
                    else:
                        await interaction.followup.send(f"❌ HTTP `{r.status}` — не удалось загрузить.", ephemeral=True)
                        return
        except Exception as e:
            await interaction.followup.send(f"❌ Ошибка запроса: `{e}`", ephemeral=True)
            return

    if not raw_code:
        embed = discord.Embed(title="🔐 Aqua Obfuscator", color=0x4f8eff)
        embed.add_field(
            name="Использование",
            value=(
                "`/obfuscate file:` — прикрепи `.lua` / `.txt` файл\n"
                "`/obfuscate url:` — вставь raw ссылку на скрипт"
            ),
            inline=False
        )
        embed.add_field(
            name="Настройки",
            value=(
                "• `junk_density` — плотность мусора [low/med/high/extreme]\n"
                "• `str_layers` — слои шифрования строк [2/4/6/8/12]\n"
                "• `mba_depth` — глубина MBA [1–4]\n"
                "• `const_shuffle` — перемешивание констант [ON/OFF]\n"
                "• `op_encrypt` — шифрование опкодов [ON/OFF]\n"
                "• `dead_code` — мёртвый код [ON/OFF]"
            ),
            inline=False
        )
        embed.set_footer(text=f"Aqua Obfuscator v{VERSION}")
        await interaction.followup.send(embed=embed)
        return

    if len(raw_code) > 200_000:
        await interaction.followup.send("❌ Файл слишком большой — максимум **200 KB**.", ephemeral=True)
        return

    cfg = {
        'junkDensity':  junk_density.value if junk_density else 'med',
        'strLayers':    int(str_layers.value) if str_layers else 4,
        'mbaDepth':     int(mba_depth.value) if mba_depth else 3,
        'constShuffle': const_shuffle,
        'opEncrypt':    op_encrypt,
        'deadCode':     dead_code,
    }

    t_start = time.perf_counter()
    try:
        ob = LuaObfuscator(cfg)
        result = ob.obfuscate(raw_code)
    except Exception as e:
        embed = discord.Embed(
            title="⚠️ Ошибка обфускации",
            description=f"```\n{str(e)[:1000]}\n```",
            color=0xff4560
        )
        embed.set_footer(text=f"Aqua Obfuscator v{VERSION}")
        await interaction.followup.send(embed=embed)
        return
    t_elapsed = time.perf_counter() - t_start

    code  = result['code']
    stats = result['stats']

    junk_label  = junk_density.name  if junk_density  else "Medium — баланс (рекомендуется)"
    layer_label = str_layers.name    if str_layers    else "4 слоя (рекомендуется)"
    mba_label   = mba_depth.name     if mba_depth     else "3 — рекомендуется"

    embed = discord.Embed(title="✅ Обфускация завершена", color=0x2dff8e)
    embed.add_field(name="📁 Файл",       value=f"`{source_name}`",                                      inline=True)
    embed.add_field(name="⏱ Время",       value=f"`{t_elapsed:.3f}s`",                                   inline=True)
    embed.add_field(name="📊 Score",       value=f"`{score_bar(stats['score'])}` {stats['score']}/10",    inline=False)
    embed.add_field(name="📦 Размер",      value=f"`{stats['srcSize']/1024:.1f} KB → {stats['outSize']/1024:.1f} KB`", inline=True)
    embed.add_field(name="📈 Раздутие",    value=f"`{((stats['outSize']/stats['srcSize'])-1)*100:.0f}%`", inline=True)
    embed.add_field(name="🔢 Инструкции", value=f"`{stats['instrCount']:,}`",                            inline=True)
    embed.add_field(name="🔑 Константы",  value=f"`{stats['constCount']}`",                              inline=True)
    embed.add_field(name="🌀 Слои",        value=f"`{stats['layers']}`",                                  inline=True)
    embed.add_field(name="🧮 MBA depth",  value=f"`x{stats['mbaDepth']}`",                               inline=True)
    embed.add_field(
        name="⚙️ Настройки",
        value=(
            f"Junk: `{junk_label.split(' —')[0]}`  "
            f"Layers: `{layer_label.split(' ')[0]}`  "
            f"MBA: `{mba_label.split(' —')[0]}`\n"
            f"Shuffle: `{'ON' if const_shuffle else 'OFF'}`  "
            f"OpEncrypt: `{'ON' if op_encrypt else 'OFF'}`  "
            f"DeadCode: `{'ON' if dead_code else 'OFF'}`"
        ),
        inline=False
    )
    embed.set_footer(text=f"Aqua Obfuscator v{VERSION} • {source_name}")

    out_filename = f"obf_{source_name}" if source_name.endswith('.lua') else f"obf_{source_name}.lua"
    file_obj = discord.File(io.BytesIO(code.encode('utf-8')), filename=out_filename)

    await interaction.followup.send(embed=embed, file=file_obj)


@client.event
async def on_ready():
    await tree.sync()
    await client.change_presence(
        activity=discord.Activity(
            type=discord.ActivityType.watching,
            name=f"/obfuscate — v{VERSION}"
        )
    )
    print(f"[AquaObfuscator] Online — {client.user} — v{VERSION}")


client.run(os.environ["DISCORD_TOKEN"])
