export type Point = [number, number];
export type Road = { store: "hanoi" | "hcmc"; bounds: [number, number, number, number]; line: Point[] };

/** Metres between two points, on a flat map: a ride inside one city. The server measures the same way. */
export function distance([west, south]: Point, [east, north]: Point) {
  return Math.hypot((east - west) * Math.cos(south * Math.PI / 180), north - south) * 111_195;
}

/** The point at this share of the road, and the part of the road already ridden. */
export function along(line: Point[], share: number): { here: Point; ridden: Point[] } {
  const legs = line.slice(1).map((point, index) => distance(line[index], point));
  let left = legs.reduce((sum, leg) => sum + leg, 0) * share;
  for (const [index, leg] of legs.entries()) {
    if (left < leg) {
      const [a, b] = [line[index], line[index + 1]];
      const here: Point = [a[0] + (b[0] - a[0]) * left / leg, a[1] + (b[1] - a[1]) * left / leg];
      return { here, ridden: [...line.slice(0, index + 1), here] };
    }
    left -= leg;
  }
  return { here: line[line.length - 1], ridden: line };
}
