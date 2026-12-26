import { Combobox as ComboboxPrimitive } from "@base-ui/react";
import { useEffect, useRef, useState } from "react";
import { Combobox, ComboboxContent, ComboboxEmpty, ComboboxInput, ComboboxItem, ComboboxList } from "./components/ui/combobox";

export interface Province { code: string; name_vi: string; name_en: string; wards: string[] }

/** Without `places` the list is still loading: an Enter waits for it and then takes the first match. */
export function PlacePicker<Place>({ label, placeholder, empty, loading, field, places, name, value, onChange, ...input }: {
  label: string; placeholder: string; empty: string; loading?: string; field: string; places?: Place[]; name: (place: Place) => string; value: Place | null; onChange: (place: Place | null) => void; "aria-invalid"?: boolean; "aria-describedby"?: string;
}) {
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLInputElement>(null);
  const entered = useRef("");
  const { contains } = ComboboxPrimitive.useFilter();
  useEffect(() => {
    // Other text by now, or none after leaving the field: the customer has moved on.
    if (!places || !entered.current || box.current?.value !== entered.current) return;
    const match = places.find((place) => contains(place, entered.current, name));
    entered.current = "";
    if (!match) return;
    onChange(match);
    setOpen(false);
  }, [places]);
  return <label>{label}<Combobox name={field} items={places ?? []} itemToStringLabel={name} value={value} onValueChange={onChange} open={open} onOpenChange={setOpen} required autoHighlight>
    {/* The first letter typed after a tap replaces the chosen place, as after Tab. */}
    <ComboboxInput ref={box} placeholder={placeholder} onClick={(event) => event.currentTarget.select()} onKeyDown={(event) => {
      if (places || event.key !== "Enter" || !event.currentTarget.value.trim()) return;
      event.preventDefault();
      event.preventBaseUIHandler();
      entered.current = event.currentTarget.value;
    }} {...input} />
    <ComboboxContent>
      <ComboboxEmpty>{places ? empty : loading}</ComboboxEmpty>
      <ComboboxList>{(place: Place) => <ComboboxItem key={name(place)} value={place} className="min-h-11 text-base">{name(place)}</ComboboxItem>}</ComboboxList>
    </ComboboxContent>
  </Combobox></label>;
}
