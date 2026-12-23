// Squarified treemap (Bruls, Huizing, van Wijk 2000): rectangles with areas in proportion to `size`, as square as possible.
export function treemap(items, width, height) {
  const total = items.reduce((sum, item) => sum + item.size, 0);
  if (!total) return [];
  const scale = (width * height) / total, boxes = [];
  let rest = [...items].sort((a, b) => b.size - a.size).map((item) => ({ item, area: item.size * scale }));
  let x = 0, y = 0, w = width, h = height;
  const worst = (row, sum, side) => Math.max(...row.map((r) => Math.max((side * side * r.area) / (sum * sum), (sum * sum) / (side * side * r.area))));
  while (rest.length) {
    const side = Math.min(w, h), row = [rest[0]];
    let sum = rest[0].area;
    while (row.length < rest.length) {
      const next = rest[row.length];
      if (worst([...row, next], sum + next.area, side) > worst(row, sum, side)) break;
      row.push(next); sum += next.area;
    }
    const thick = sum / side;
    let along = 0;
    for (const { item, area } of row) {
      const long = area / thick;
      boxes.push(w >= h ? { item, x, y: y + along, w: thick, h: long } : { item, x: x + along, y, w: long, h: thick });
      along += long;
    }
    if (w >= h) { x += thick; w -= thick; } else { y += thick; h -= thick; }
    rest = rest.slice(row.length);
  }
  return boxes;
}
