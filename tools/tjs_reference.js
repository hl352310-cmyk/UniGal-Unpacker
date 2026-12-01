/*
 * xp3filter.tjs 的 Node.js 参考实现（严格逐行翻译）。
 *
 * 用途：与 Python cxdec_tjs.py 交叉验证，定位解密差异。
 * JS 的位运算天然执行 ToInt32（与 Kirikiri TJS 的 tjs_int 语义一致），
 * 因此比 Python 的整数模拟更接近真实运行时。
 *
 * 用法: node tools/tjs_reference.js <ecb.json> <input.json>
 *   input.json: [{"h": 0x..., "data": "<hex>"}, ...]
 *   输出: 每个条目的解密 hex，每行一个 JSON
 */

const fs = require('fs');
const ECB = JSON.parse(fs.readFileSync(process.argv[2], 'utf8'));
const U32 = 0xFFFFFFFF;

// xcode_op_* 常量（游戏脚本原文）
const MOV_VAL = 0, MOV_REG = 1, NOT = 2, NEG = 3, INC = 4, DEC = 5;
const ADD_VAL = 6, SUB_VAL = 7, XOR_VAL = 8, ADD_REG = 9, SUB_REG = 10;
const PUSH = 11, POP = 12, SHR_REG = 13, SHL_REG = 14, IMUL_REG = 15;
const LOAD_ARG = 16, INTERLACE = 79, TABLE_ECB = 80;

// TJS: xcode_seed = (1103515245*seed + 12345) & 0xFFFFFFFF;
//      return (xcode_seed ^ (seed<<16) ^ (seed>>16)) & 0xFFFFFFFF;
// JS:  * 是 double 乘法（与 TJS 的 tjs_int*int → double 一致）
function xcodeRand(seed) {
    // TJS 的 tjs_int 乘法是精确 32 位整数（不是 double）。
    // 用 BigInt 模拟，避免 JS Number 在 >2^53 时丢精度。
    const next = Number((BigInt(1103515245) * BigInt(seed) + 12345n) & 0xFFFFFFFFn);
    const out = ((next ^ (seed << 16) ^ (seed >>> 16))) >>> 0;
    return [out, next];
}

class Gen {
    constructor(seed) {
        this.seed = seed;
        this.code = [[9]];          // TJS: xcode = [5+4]
    }
    rand() {
        const [out, next] = xcodeRand(this.seed);
        this.seed = next;
        return out;
    }
    push(n, inst) {
        this.code[0][0] += n;
        if (this.code[0][0] > 128) return false;
        this.code.push(inst);
        return true;
    }
    firstStage() {
        switch (this.rand() % 3) {
            case 2: // ECB table
                this.code[0][0] += 7;
                if (this.code[0][0] > 128) return false;
                return this.push(4, [MOV_VAL, ECB[this.rand() & 0x3FF]]);
            case 1: // load arg
                this.code[0][0] += 1;
                if (this.code[0][0] > 128) return false;
                return this.push(4, [MOV_VAL, this.rand()]);
            case 0:
                return this.push(2, [LOAD_ARG]);
        }
        return true;
    }
    stage0(stage) {
        stage--;
        if (stage === 0) return this.firstStage();
        if (this.rand() & 1) {
            if (!this.stage1(stage)) return false;
        } else if (!this.stage0(stage)) return false;
        switch (this.rand() & 7) {
            case 5: return this.push(2, [NOT]);
            case 4: return this.push(2, [NEG]);
            case 2: return this.push(1, [INC]);
            case 6: return this.push(1, [DEC]);
            case 7: return this.push(21, [INTERLACE]);
            case 3:
                this.code[0][0] += 1;
                if (this.code[0][0] > 128) return false;
                return this.push(4, [XOR_VAL, this.rand()]);
            case 0:
                this.code[0][0] += 1;
                if (this.code[0][0] > 128) return false;
                return this.push(4, [this.rand() & 1 ? ADD_VAL : SUB_VAL, this.rand()]);
            case 1: return this.push(13, [TABLE_ECB]);
        }
        return true;
    }
    stage1(stage) {
        stage--;
        if (stage === 0) return this.firstStage();
        if (!this.push(1, [PUSH])) return false;
        if (this.rand() & 1) { if (!this.stage1(stage)) return false; }
        else if (!this.stage0(stage)) return false;
        if (!this.push(2, [MOV_REG])) return false;
        if (this.rand() & 1) { if (!this.stage1(stage)) return false; }
        else if (!this.stage0(stage)) return false;
        let ok;
        switch (this.rand() % 6) {
            case 2: ok = this.push(2, [ADD_REG]); break;
            case 5: ok = this.push(2, [SUB_REG]); break;
            case 0: ok = this.push(2, [NEG]) && this.push(2, [ADD_REG]); break;
            case 3: ok = this.push(3, [IMUL_REG]); break;
            case 1: ok = this.push(9, [SHL_REG]); break;
            case 4: ok = this.push(9, [SHR_REG]); break;
        }
        return ok && this.push(1, [POP]);
    }
    build() {
        for (let stage = 5; stage > 0; stage--) {
            this.code = [[9]];
            if (this.stage1(stage) && this.code[0][0] + 5 + 1 <= 128) return this.code;
        }
        return null;
    }
}

// TJS xcode_execute 严格逐行
function execute(prog, arg) {
    let reg = 0, reg2 = 0;
    const stack = [];
    for (let i = 1; i < prog.length; i++) {
        const inst = prog[i];
        switch (inst[0]) {
            case MOV_VAL: reg = inst[1]; break;
            case LOAD_ARG: reg = arg; break;
            case MOV_REG: reg2 = reg; break;
            case NOT: reg = (reg ^ 0xFFFFFFFF) >>> 0; break;
            case NEG: reg = (0 - reg) & U32; break;
            case INC: reg = (reg + 1) & U32; break;
            case DEC: reg = (reg - 1) & U32; break;
            case ADD_VAL: reg = (reg + inst[1]) & U32; break;
            case SUB_VAL: reg = (reg - inst[1]) & U32; break;
            case XOR_VAL: reg = (reg ^ inst[1]) >>> 0; break;
            case ADD_REG: reg = (reg + reg2) & U32; break;
            case SUB_REG: reg = (reg - reg2) & U32; break;
            case PUSH: stack.push(reg2); break;
            case POP: reg2 = stack.pop(); break;
            case SHR_REG: reg = (reg >>> (reg2 & 0xF)); break;
            case SHL_REG: reg = ((reg << (reg2 & 0xF)) >>> 0); break;
            case IMUL_REG: reg = Math.imul(reg, reg2) >>> 0; break;
            case TABLE_ECB: reg = ECB[reg & 0x3FF]; break;
            case INTERLACE:
                reg = (((reg & 0xAAAAAAAA) >>> 1) | ((reg & 0x55555555) << 1)) >>> 0;
                break;
        }
    }
    return reg & U32;
}

const cache = {};
function xcode(hash) {
    const index = hash & 0x7F;
    const arg = (hash >>> 7);
    if (!cache[index]) cache[index] = new Gen(index).build();
    return [execute(cache[index], arg), execute(cache[index], (arg ^ U32) >>> 0)];
}

function decodeChunk(h, offset, data) {
    const ret = xcode(h);
    const key_8 = (ret[0] >>> 8) & 0xFF;
    const key_9 = (ret[0] >>> 16) & 0xFF;
    let key_10 = ret[0] & 0xFF;
    let key1 = (ret[1] >>> 16);
    let key2 = (ret[1] & 0xFFFF);
    if (key1 === key2) key2++;
    if (!key_10) key_10 = 1;
    const out = Buffer.from(data);
    if (key2 >= offset && key2 < offset + out.length) out[key2 - offset] ^= key_9;
    if (key1 >= offset && key1 < offset + out.length) out[key1 - offset] ^= key_8;
    for (let i = 0; i < out.length; i++) out[i] ^= key_10;
    return out;
}

function decrypt(h, offset, data) {
    const boundary = (h & 0x134) + 0x736;
    if (offset < boundary) {
        const n = Math.min(boundary - offset, data.length);
        return Buffer.concat([
            decodeChunk(h, offset, data.subarray(0, n)),
            decodeChunk((((h >>> 16) ^ h) >>> 0), offset + n, data.subarray(n))
        ]);
    }
    return decodeChunk((((h >>> 16) ^ h) >>> 0), offset, data);
}

if (process.env.DEBUG_REF) {
    for (const seed of [0x46,0x47,0x49,0x6a]) {
        const g = new Gen(seed); const prog = g.build();
        console.log('seed', seed.toString(16), 'len', prog[0][0], 'ops', prog.slice(1).map(x=>x[0]).join(','));
        console.log('  exec(0):', execute(prog,0).toString(16));
    }
    process.exit(0);
}
const input = JSON.parse(fs.readFileSync(process.argv[3], 'utf8'));
for (const it of input) {
    const out = decrypt(it.h, 0, Buffer.from(it.data, 'hex'));
    console.log(JSON.stringify({ h: it.h, hex: out.toString('hex') }));
}
