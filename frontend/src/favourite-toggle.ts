/** What the hearts show: what the shop holds, under what was pressed and is still on its way. */
export function favouriteStore(send: (slug: string, on: boolean) => Promise<void>, changed: () => void = () => {}) {
  let held = new Set<string>();
  const wanted = new Map<string, boolean>();
  let sent = 0;
  const isOn = (slug: string) => wanted.get(slug) ?? held.has(slug);
  return {
    isOn,
    /** Call before asking the shop; the answer is dropped if a press was sent after. */
    loading() {
      const at = sent;
      return (slugs: string[]) => {
        if (at !== sent) return;
        held = new Set(slugs);
        changed();
      };
    },
    /** One request per product at a time, then again until the shop holds what the heart shows. */
    async press(slug: string) {
      const busy = wanted.has(slug);
      wanted.set(slug, !isOn(slug));
      changed();
      if (busy) return;
      try {
        for (let on = wanted.get(slug)!; on !== held.has(slug); on = wanted.get(slug)!) {
          sent += 1;
          await send(slug, on);
          if (on) held.add(slug);
          else held.delete(slug);
        }
      } finally {
        wanted.delete(slug);
        changed();
      }
    },
  };
}
