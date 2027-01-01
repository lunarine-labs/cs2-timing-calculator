// All coordinates remain in Source world space until the final drawing transform.
// Height comes from the triangle directly under the cursor, not a nearby centroid.
export function floorZ(corners, x, y) {
  const [ax, ay, az] = corners[0];
  for (let i = 1; i < corners.length - 1; i++) {
    const [bx, by, bz] = corners[i],
      [cx, cy, cz] = corners[i + 1];
    const det = (bx - ax) * (cy - ay) - (by - ay) * (cx - ax);
    if (Math.abs(det) < 1e-7) continue;
    const u = ((x - ax) * (cy - ay) - (y - ay) * (cx - ax)) / det;
    const v = ((bx - ax) * (y - ay) - (by - ay) * (x - ax)) / det;
    if (Math.min(u, v, 1 - u - v) >= -1e-7) return az + u * (bz - az) + v * (cz - az);
  }
  return null;
}

function polygon(path, points) {
  path.moveTo(points[0][0], points[0][1]);
  for (const p of points.slice(1)) path.lineTo(p[0], p[1]);
  path.closePath();
}

export class Surface {
  constructor(data) {
    this.level = data.level;
    this.start = data.start;
    this.end = data.end;
    this.faces = data.faces
      .map(([i, both, ...pts]) => {
        const xs = pts.map((p) => p[0]),
          ys = pts.map((p) => p[1]),
          zs = pts.map((p) => p[2]);
        return {
          name: data.names[i],
          both,
          pts,
          z: zs.reduce((a, b) => a + b) / pts.length,
          lo: Math.min(...zs),
          hi: Math.max(...zs),
          x0: Math.min(...xs),
          x1: Math.max(...xs),
          y0: Math.min(...ys),
          y1: Math.max(...ys),
        };
      })
      .sort((a, b) => a.z - b.z);
    const low = (k) => Math.min(...this.faces.map((f) => f[k])),
      high = (k) => Math.max(...this.faces.map((f) => f[k]));
    this.left = low('x0');
    this.top = high('y1');
    this.width = high('x1') - this.left;
    this.height = this.top - low('y0');
    this.center = [this.left + this.width / 2, this.top - this.height / 2];
    this.walls = data.walls;
    this.slices =
      this.level === 'de_nuke'
        ? [
            ['B 层', -Infinity, -520],
            ['A 层', -520, -270],
            ['高处', -270, Infinity],
          ]
        : this.level === 'de_overpass'
          ? [
              ['下层', -Infinity, 320],
              ['上层', 320, Infinity],
            ]
          : [];
    this.slice(null);
  }
  slice(index) {
    this.active = index == null ? null : this.slices[index];
    this.visible = this.faces.filter((f) => !this.active || (f.hi >= this.active[1] && f.lo < this.active[2]));
    this.rasterize(this.walls);
  }
  inSlice(z) {
    return !this.active || (z >= this.active[1] && z < this.active[2]);
  }
  at(x, y, role, complete = false) {
    const list = [];
    for (const f of complete ? this.faces : this.visible) {
      if (x < f.x0 || x > f.x1 || y < f.y0 || y > f.y1 || (role === 'end' && !f.both)) continue;
      const z = floorZ(f.pts, x, y);
      if (z == null || (!complete && !this.inSlice(z)) || list.some((item) => Math.abs(item.p[2] - z) < 1))
        continue;
      list.push({ p: [x, y, z], name: f.name, both: f.both });
    }
    return list.sort((a, b) => b.p[2] - a.p[2]);
  }
  rasterize(walls) {
    // A cached top-down relief of the actual walkable polygons. The outward strokes
    // are border decoration only and never participate in input hit testing.
    const canvas = document.createElement('canvas');
    const k = 2460 / Math.max(this.width, this.height),
      pad = 280;
    canvas.width = Math.ceil((this.width + pad * 2) * k);
    canvas.height = Math.ceil((this.height + pad * 2) * k);
    const c = canvas.getContext('2d');
    c.setTransform(k, 0, 0, -k, (pad - this.left) * k, (pad + this.top) * k);
    c.lineJoin = 'round';
    const all = new Path2D(),
      buckets = new Map(),
      sites = new Path2D(),
      steps = new Path2D();
    for (const f of this.visible) {
      polygon(all, f.pts);
      const n = Math.round(f.z / 45);
      if (!buckets.has(n)) buckets.set(n, new Path2D());
      polygon(buckets.get(n), f.pts);
      if (f.name === 'BombsiteA' || f.name === 'BombsiteB') polygon(sites, f.pts);
      if (f.hi - f.lo > 14) {
        for (let z = Math.ceil(f.lo / 10) * 10; z < f.hi; z += 10) {
          const points = [];
          f.pts.forEach((a, i) => {
            const b = f.pts[(i + 1) % f.pts.length];
            if (a[2] <= z === b[2] <= z) return;
            const t = (z - a[2]) / (b[2] - a[2]);
            points.push([a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t]);
          });
          if (points.length === 2) {
            steps.moveTo(...points[0]);
            steps.lineTo(...points[1]);
          }
        }
      }
    }
    const paint = (p, line, size, fill) => {
      if (line) {
        c.lineWidth = size;
        c.strokeStyle = line;
        c.stroke(p);
      }
      if (fill) {
        c.fillStyle = fill;
        c.fill(p);
      }
    };
    const wall = new Path2D();
    for (const [x, y, u, v] of walls || []) {
      wall.moveTo(x, y);
      wall.lineTo(u, v);
    }
    // The unfolded drawing stays in the same XY projection as picking.
    // These short shadows describe the thickness of a paper cut, not a Z offset.
    const paper = '#fffdf5';
    paint(wall, '#6f939e24', 8);
    paint(wall, '#38647b4a', 2.8);
    c.save();
    c.globalCompositeOperation = 'destination-in';
    for (const row of [false, true]) {
      const g = row
        ? c.createLinearGradient(0, this.top + pad, 0, this.top - this.height - pad)
        : c.createLinearGradient(this.left - pad, 0, this.left + this.width + pad, 0);
      g.addColorStop(0, 'transparent');
      g.addColorStop(.14, 'black');
      g.addColorStop(.86, 'black');
      g.addColorStop(1, 'transparent');
      c.fillStyle = g;
      c.fillRect(this.left - pad, this.top + pad, this.width + 2 * pad, -this.height - 2 * pad);
    }
    c.restore();
    c.save();
    c.translate(14,-29);
    paint(all, '#304e6019', 48, '#304e6019');
    paint(all, '#304e6026', 30, '#304e6026');
    c.restore();
    c.save();
    c.translate(4,-16);
    paint(all, '#44647b', 22, '#86a9ba');
    paint(all, '#a6bfcb', 12);
    c.restore();
    paint(all, '#243e4d', 22, paper);
    paint(all, paper, 11, '#bedce7');
    const med = this.faces[Math.floor(this.faces.length / 2)].z;
    for (const [n, p] of buckets) {
      const t = Math.min(20, Math.max(-22, Math.round((n * 45 - med) / 6)));
      const base = `rgb(${183 + t} ${213 + t} ${226 + t * 0.84})`;
      paint(p, base, 3, base);
    }
    // Keep stair treads and elevation breaks visible without tracing each triangle.
    for (const p of buckets.values()) paint(p, '#33789530', 3);
    paint(steps, '#4075909c', 3.5);
    c.save();
    c.clip(sites);
    paint(sites, null, 0, '#f1e3ab');
    c.beginPath();
    for (let x = this.left - this.height; x <= this.left + this.width; x += 43) {
      c.moveTo(x, this.top - this.height);
      c.lineTo(x + this.height, this.top);
    }
    c.strokeStyle = '#ac894d88';
    c.lineWidth = 5;
    c.stroke();
    c.restore();
    // Ink aligned with the actual outline. The navmesh checkbox still reveals subdivisions.
    c.save();
    c.clip(all);
    c.globalCompositeOperation='source-atop';
    paint(wall, '#3775992a', 3.7);
    c.restore();
    this.all = all;
    // Shrink thin outlines in 2:1 steps so they survive at whole-map and mobile sizes.
    this.levels = [canvas];
    while (this.levels.at(-1).width > 640) {
      const previous = this.levels.at(-1);
      const small = document.createElement('canvas');
      small.width = Math.ceil(previous.width / 2);
      small.height = Math.ceil(previous.height / 2);
      small.getContext('2d').drawImage(previous, 0, 0, small.width, small.height);
      this.levels.push(small);
    }
    this.rasterBox = [this.left - pad, this.top + pad, canvas.width / k, canvas.height / k];
  }
  draw(c, project, k, mesh) {
    const [x, y, w, h] = this.rasterBox;
    const [l, t] = project([x, y]);
    c.save();
    c.imageSmoothingQuality = 'high';
    const pixels = Math.abs(w * k * c.getTransform().a);
    let image = this.levels[0];
    for (const level of this.levels) {
      if (level.width < pixels) break;
      image = level;
    }
    c.drawImage(image, l, t, w * k, h * k);
    if (mesh) {
      const [px, py] = project([0, 0]);
      c.translate(px, py);
      c.scale(k, -k);
      c.lineWidth = 0.65 / k;
      c.strokeStyle = '#14587794';
      c.stroke(this.all);
    }
    c.restore();
  }
}
