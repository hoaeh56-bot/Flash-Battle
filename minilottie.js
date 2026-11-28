/* Мини-проигрыватель Lottie для canvas (без внешних библиотек).
   Поддерживает: слои-фигуры и null-слои с родителями, группы, пути, заливку/обводку,
   линейные и радиальные градиенты, trim paths, трек-маски (alpha matte), анимацию свойств с кривыми. */
(function () {
  "use strict";
  const asArr = (v) => (Array.isArray(v) ? v : [v]);
  const num = (v) => (Array.isArray(v) ? v[0] : v);

  function bezierEase(x1, y1, x2, y2) {
    return (x) => {
      if (x <= 0) return 0;
      if (x >= 1) return 1;
      let lo = 0, hi = 1, t = x;
      for (let i = 0; i < 24; i++) {
        const cx = 3 * x1 * t * (1 - t) * (1 - t) + 3 * x2 * t * t * (1 - t) + t * t * t;
        if (Math.abs(cx - x) < 1e-5) break;
        if (cx < x) lo = t; else hi = t;
        t = (lo + hi) / 2;
      }
      return 3 * y1 * t * (1 - t) * (1 - t) + 3 * y2 * t * t * (1 - t) + t * t * t;
    };
  }

  // подготовка анимированного свойства: возвращает функцию (кадр) -> значение
  function makeProp(p, def, isShape) {
    if (p === undefined || p === null) return () => def;
    if (!p.a) {
      const v = p.k;
      return () => v;
    }
    const kfs = p.k;
    const n = kfs.length;
    const segs = kfs.map((k, i) => {
      const nx = kfs[i + 1];
      const s = k.s !== undefined ? k.s : (kfs[i - 1] && kfs[i - 1].e);
      const e = nx ? (nx.s !== undefined ? nx.s : k.e) : s;
      const eas = [];
      if (k.o && k.i && !k.h) {
        const ox = asArr(k.o.x), oy = asArr(k.o.y), ix = asArr(k.i.x), iy = asArr(k.i.y);
        const dims = Math.max(ox.length, ix.length);
        for (let d = 0; d < dims; d++) {
          eas.push(bezierEase(ox[Math.min(d, ox.length - 1)], oy[Math.min(d, oy.length - 1)],
            ix[Math.min(d, ix.length - 1)], iy[Math.min(d, iy.length - 1)]));
        }
      }
      return { t: k.t, s, e, h: !!k.h, eas };
    });
    const lerpV = (a, b, u) => a + (b - a) * u;
    return (t) => {
      if (t <= segs[0].t) return segs[0].s;
      const last = segs[n - 1];
      if (t >= last.t) return last.s !== undefined ? last.s : segs[n - 2].e;
      let i = 0;
      while (i < n - 2 && t >= segs[i + 1].t) i++;
      const sg = segs[i], nx = segs[i + 1];
      if (sg.h) return sg.s;
      const u = (t - sg.t) / (nx.t - sg.t);
      if (isShape) {
        const A = sg.s[0], B = sg.e[0], ease = sg.eas[0] ? sg.eas[0](u) : u;
        const mix = (la, lb) => la.map((pt, j) => [lerpV(pt[0], lb[j][0], ease), lerpV(pt[1], lb[j][1], ease)]);
        return { v: mix(A.v, B.v), i: mix(A.i, B.i), o: mix(A.o, B.o), c: A.c };
      }
      const s = asArr(sg.s), e = asArr(sg.e);
      const out = s.map((a, d) => {
        const f = sg.eas.length ? sg.eas[Math.min(d, sg.eas.length - 1)](u) : u;
        return lerpV(a, e[d], f);
      });
      return out;
    };
  }

  // подготовка трансформации (ks слоя или tr группы)
  function makeTransform(ks) {
    const a = makeProp(ks.a, [0, 0, 0]);
    let p;
    if (ks.p && ks.p.s) {
      const px = makeProp(ks.p.x, 0), py = makeProp(ks.p.y, 0);
      p = (t) => [num(px(t)), num(py(t))];
    } else p = makeProp(ks.p, [0, 0, 0]);
    const s = makeProp(ks.s, [100, 100, 100]);
    const r = makeProp(ks.r !== undefined ? ks.r : ks.rz, 0);
    const o = makeProp(ks.o, 100);
    const sk = makeProp(ks.sk, 0), sa = makeProp(ks.sa, 0);
    return (t) => ({ a: a(t), p: p(t), s: s(t), r: num(r(t)), o: num(o(t)), sk: num(sk(t)), sa: num(sa(t)) });
  }
  function applyTransform(ctx, m) {
    ctx.translate(m.p[0], m.p[1]);
    if (m.r) ctx.rotate((m.r * Math.PI) / 180);
    if (m.sk) {
      const sa = (m.sa * Math.PI) / 180;
      ctx.rotate(-sa); ctx.transform(1, 0, Math.tan((-m.sk * Math.PI) / 180), 1, 0, 0); ctx.rotate(sa);
    }
    ctx.scale(m.s[0] / 100, m.s[1] / 100);
    ctx.translate(-m.a[0], -m.a[1]);
  }

  // ---- пути ----
  function tracePath(ctx, sh) {
    if (sh.poly) {
      sh.poly.forEach((pt, j) => (j ? ctx.lineTo(pt[0], pt[1]) : ctx.moveTo(pt[0], pt[1])));
      return;
    }
    const { v, i, o, c } = sh, n = v.length;
    if (!n) return;
    ctx.moveTo(v[0][0], v[0][1]);
    const segs = c ? n : n - 1;
    for (let j = 0; j < segs; j++) {
      const a = j, b = (j + 1) % n;
      ctx.bezierCurveTo(v[a][0] + o[a][0], v[a][1] + o[a][1], v[b][0] + i[b][0], v[b][1] + i[b][1], v[b][0], v[b][1]);
    }
    if (c) ctx.closePath();
  }
  function flatten(sh) {
    const { v, i, o, c } = sh, n = v.length, pts = [];
    if (!n) return pts;
    pts.push([v[0][0], v[0][1]]);
    const segs = c ? n : n - 1, N = 14;
    for (let j = 0; j < segs; j++) {
      const a = j, b = (j + 1) % n;
      const p0 = v[a], p1 = [p0[0] + o[a][0], p0[1] + o[a][1]], p3 = v[b], p2 = [p3[0] + i[b][0], p3[1] + i[b][1]];
      for (let k = 1; k <= N; k++) {
        const u = k / N, w = 1 - u;
        pts.push([w * w * w * p0[0] + 3 * w * w * u * p1[0] + 3 * w * u * u * p2[0] + u * u * u * p3[0],
          w * w * w * p0[1] + 3 * w * w * u * p1[1] + 3 * w * u * u * p2[1] + u * u * u * p3[1]]);
      }
    }
    return pts;
  }
  function subPoly(pts, cum, d0, d1) {
    const out = [];
    const at = (d) => {
      let k = 1;
      while (k < cum.length - 1 && cum[k] < d) k++;
      const l = cum[k] - cum[k - 1] || 1, u = Math.min(1, Math.max(0, (d - cum[k - 1]) / l));
      return [pts[k - 1][0] + (pts[k][0] - pts[k - 1][0]) * u, pts[k - 1][1] + (pts[k][1] - pts[k - 1][1]) * u];
    };
    out.push(at(d0));
    for (let k = 1; k < cum.length - 1; k++) if (cum[k] > d0 && cum[k] < d1) out.push(pts[k]);
    out.push(at(d1));
    return out;
  }
  function trimPath(sh, s, e, off) {
    const pts = sh.poly || flatten(sh);
    if (pts.length < 2) return [sh];
    const cum = [0];
    for (let k = 1; k < pts.length; k++) cum.push(cum[k - 1] + Math.hypot(pts[k][0] - pts[k - 1][0], pts[k][1] - pts[k - 1][1]));
    const total = cum[cum.length - 1];
    if (!total) return [sh];
    let a = Math.min(s, e) + off, b = Math.max(s, e) + off;
    if (b - a >= 1) return [sh.poly ? sh : { poly: pts }];
    a -= Math.floor(a); b = a + (Math.max(s, e) - Math.min(s, e));
    const res = [];
    if (b <= 1) { if (b > a) res.push({ poly: subPoly(pts, cum, a * total, b * total) }); }
    else { res.push({ poly: subPoly(pts, cum, a * total, total) }); res.push({ poly: subPoly(pts, cum, 0, (b - 1) * total) }); }
    return res;
  }

  // ---- градиенты ----
  function makeGradStops(g, t) {
    const arr = g.k ? makeProp(g.k, [])(t) : [];
    const n = g.p, cols = [], alph = [];
    for (let k = 0; k < n; k++) cols.push([arr[k * 4], arr[k * 4 + 1], arr[k * 4 + 2], arr[k * 4 + 3]]);
    for (let k = n * 4; k + 1 < arr.length; k += 2) alph.push([arr[k], arr[k + 1]]);
    const lerpAt = (list, pos, ix) => {
      if (!list.length) return null;
      if (pos <= list[0][0]) return list[0].slice(1);
      for (let k = 1; k < list.length; k++) if (pos <= list[k][0]) {
        const u = (pos - list[k - 1][0]) / (list[k][0] - list[k - 1][0] || 1);
        return list[k].slice(1).map((v, d) => list[k - 1][d + 1] + (v - list[k - 1][d + 1]) * u);
      }
      return list[list.length - 1].slice(1);
    };
    const positions = [...new Set([...cols.map((c) => c[0]), ...alph.map((a) => a[0])])].sort((x, y) => x - y);
    return positions.map((pos) => {
      const c = lerpAt(cols, pos), a = alph.length ? lerpAt(alph, pos)[0] : 1;
      return [Math.min(1, Math.max(0, pos)), `rgba(${Math.round(c[0] * 255)},${Math.round(c[1] * 255)},${Math.round(c[2] * 255)},${a})`];
    });
  }

  // ---- подготовка элементов группы ----
  function prepItems(items) {
    return items.filter((it) => !it.hd).map((it) => {
      const o = { ty: it.ty, raw: it };
      switch (it.ty) {
        case "sh": o.path = makeProp(it.ks, null, true); break;
        case "gr": o.items = prepItems(it.it); break;
        case "tr": o.tf = makeTransform(it); break;
        case "tm": o.s = makeProp(it.s, 0); o.e = makeProp(it.e, 100); o.o = makeProp(it.o, 0); break;
        case "fl": o.c = makeProp(it.c, [0, 0, 0]); o.op = makeProp(it.o, 100); break;
        case "st": o.c = makeProp(it.c, [0, 0, 0]); o.op = makeProp(it.o, 100); o.w = makeProp(it.w, 1); break;
        case "gf": o.op = makeProp(it.o, 100); o.s = makeProp(it.s, [0, 0]); o.e = makeProp(it.e, [0, 0]); break;
        case "gs": o.op = makeProp(it.o, 100); o.s = makeProp(it.s, [0, 0]); o.e = makeProp(it.e, [0, 0]); o.w = makeProp(it.w, 1); break;
      }
      return o;
    });
  }

  function paint(ctx, st, paths, t) {
    const it = st.raw;
    const ga = ctx.globalAlpha;
    ctx.globalAlpha = ga * (num(st.op(t)) / 100);
    ctx.beginPath();
    for (const p of paths) tracePath(ctx, p);
    let style;
    if (st.ty === "fl" || st.ty === "st") {
      const c = st.c(t);
      style = `rgb(${Math.round(c[0] * 255)},${Math.round(c[1] * 255)},${Math.round(c[2] * 255)})`;
    } else {
      const s = st.s(t), e = st.e(t);
      let g;
      if (it.t === 2) g = ctx.createRadialGradient(s[0], s[1], 0, s[0], s[1], Math.hypot(e[0] - s[0], e[1] - s[1]) || 0.01);
      else g = ctx.createLinearGradient(s[0], s[1], e[0], e[1]);
      for (const [pos, col] of makeGradStops(it.g, t)) g.addColorStop(pos, col);
      style = g;
    }
    if (st.ty === "fl" || st.ty === "gf") {
      ctx.fillStyle = style;
      ctx.fill(it.r === 2 ? "evenodd" : "nonzero");
    } else {
      ctx.strokeStyle = style;
      ctx.lineWidth = num(st.w(t));
      ctx.lineCap = ["butt", "round", "square"][(it.lc || 2) - 1];
      ctx.lineJoin = ["miter", "round", "bevel"][(it.lj || 2) - 1];
      ctx.miterLimit = it.ml || 4;
      ctx.stroke();
    }
    ctx.globalAlpha = ga;
  }

  function drawItems(ctx, items, t) {
    let paths = [], tr = null;
    const ops = [];
    for (const it of items) {
      if (it.ty === "sh") { const p = it.path(t); if (p && p.v) paths.push(p); }
      else if (it.ty === "tm") {
        const s = num(it.s(t)) / 100, e = num(it.e(t)) / 100, off = num(it.o(t)) / 360;
        if (!(s <= 0 && e >= 1 && !off)) paths = paths.flatMap((p) => trimPath(p, s, e, off));
      } else if (it.ty === "fl" || it.ty === "st" || it.ty === "gf" || it.ty === "gs") ops.push({ st: it, paths: paths.slice() });
      else if (it.ty === "gr") ops.push({ group: it });
      else if (it.ty === "tr") tr = it;
    }
    ctx.save();
    if (tr) {
      const m = tr.tf(t);
      applyTransform(ctx, m);
      ctx.globalAlpha *= m.o / 100;
    }
    for (let k = ops.length - 1; k >= 0; k--) {
      const op = ops[k];
      if (op.group) drawItems(ctx, op.group.items, t);
      else if (op.paths.length) paint(ctx, op.st, op.paths, t);
    }
    ctx.restore();
  }

  function MiniLottie(data, canvas) {
    this.d = data;
    this.canvas = canvas;
    this.ip = data.ip || 0;
    this.op = data.op || 60;
    this.fr = data.fr || 30;
    this.ctx = canvas.getContext("2d");
    this.layers = data.layers.map((l) => ({
      raw: l, ind: l.ind, parent: l.parent, st: l.st || 0, ip: l.ip, op: l.op, ty: l.ty, tt: l.tt, td: l.td,
      tf: makeTransform(l.ks || {}), items: l.ty === 4 ? prepItems(l.shapes || []) : null,
    }));
    this.byInd = {};
    this.layers.forEach((l) => { this.byInd[l.ind] = l; });
    this.tmp = [document.createElement("canvas"), document.createElement("canvas")];
  }
  MiniLottie.prototype._chain = function (ctx, l, t) {
    if (l.parent && this.byInd[l.parent]) this._chain(ctx, this.byInd[l.parent], t);
    applyTransform(ctx, l.tf(t - l.st));
  };
  MiniLottie.prototype._layer = function (ctx, l, t) {
    if (l.ty !== 4 || t < l.ip || t >= l.op) return;
    ctx.save();
    this._chain(ctx, l, t);
    ctx.globalAlpha *= l.tf(t - l.st).o / 100;
    drawItems(ctx, l.items, t - l.st);
    ctx.restore();
  };
  MiniLottie.prototype.render = function (frame) {
    const cv = this.canvas, ctx = this.ctx, W = cv.width, H = cv.height;
    const k = W / (this.d.w || 512), kh = H / (this.d.h || 512);
    ctx.setTransform(1, 0, 0, 1, 0, 0);
    ctx.clearRect(0, 0, W, H);
    const base = (c, clear) => { c.setTransform(1, 0, 0, 1, 0, 0); if (clear) c.clearRect(0, 0, W, H); c.setTransform(k, 0, 0, kh, 0, 0); };
    const L = this.layers;
    for (let i = L.length - 1; i >= 0; i--) {
      const l = L[i];
      if (l.td) continue;
      if (l.tt && L[i - 1]) {
        for (const c of this.tmp) { c.width = W; c.height = H; }
        const a = this.tmp[0].getContext("2d"), b = this.tmp[1].getContext("2d");
        base(a, true); base(b, true);
        this._layer(a, l, frame);
        this._layer(b, L[i - 1], frame);
        a.setTransform(1, 0, 0, 1, 0, 0);
        a.globalCompositeOperation = l.tt === 2 || l.tt === 4 ? "destination-out" : "destination-in";
        a.drawImage(this.tmp[1], 0, 0);
        a.globalCompositeOperation = "source-over";
        ctx.setTransform(1, 0, 0, 1, 0, 0);
        ctx.drawImage(this.tmp[0], 0, 0);
      } else {
        base(ctx, false);
        this._layer(ctx, l, frame);
      }
    }
    ctx.setTransform(1, 0, 0, 1, 0, 0);
  };
  // зацикленное воспроизведение, пока canvas в документе
  MiniLottie.prototype.play = function () {
    const t0 = performance.now(), span = this.op - this.ip, self = this;
    const step = (now) => {
      if (!self.canvas.isConnected) return;
      self.render(self.ip + (((now - t0) / 1000) * self.fr) % span);
      requestAnimationFrame(step);
    };
    requestAnimationFrame(step);
  };

  window.MiniLottie = MiniLottie;
})();
