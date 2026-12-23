import { Tabs } from "@base-ui/react/tabs";
import type { ReactNode } from "react";
import { Button } from "./components/ui/button";

/** Buttons that swap what stands below them: arrow keys move between them, Enter opens one. */
export function ViewTabs<Value extends string>({ label, value, views, choose, children }: {
  label: string; value: Value; views: (readonly [value: Value, label: string])[]; choose: (value: Value) => void; children: ReactNode;
}) {
  return <Tabs.Root value={value} onValueChange={choose}>
    <Tabs.List className="toolbar" aria-label={label}>
      {views.map(([key, name]) => <Tabs.Tab key={key} value={key} render={<Button variant="outline" />}>{name}</Tabs.Tab>)}
    </Tabs.List>
    <Tabs.Panel value={value}>{children}</Tabs.Panel>
  </Tabs.Root>;
}
