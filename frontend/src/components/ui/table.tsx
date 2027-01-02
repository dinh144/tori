import * as React from "react"
import * as Astryx from "@astryxdesign/core/Table"
import { cn } from "cn"

/** Astryx's table in its "children" form. A sortable or selectable list uses Astryx's data form directly. */
function Table(props: React.ComponentProps<typeof Astryx.Table>) {
  return <Astryx.Table data-slot="table" hasHover {...props} />
}
const TableHeader = (props: React.ComponentProps<typeof Astryx.TableHeader>) => <Astryx.TableHeader data-slot="table-header" {...props} />
const TableBody = (props: React.ComponentProps<typeof Astryx.TableBody>) => <Astryx.TableBody data-slot="table-body" {...props} />
const TableFooter = (props: React.ComponentProps<typeof Astryx.TableFooter>) => <Astryx.TableFooter data-slot="table-footer" {...props} />
const TableRow = (props: React.ComponentProps<typeof Astryx.TableRow>) => <Astryx.TableRow data-slot="table-row" {...props} />
const TableHead = ({ scope = "col", ...props }: React.ComponentProps<typeof Astryx.TableHeaderCell>) => <Astryx.TableHeaderCell data-slot="table-head" scope={scope} {...props} />
const TableCell = (props: React.ComponentProps<typeof Astryx.TableCell>) => <Astryx.TableCell data-slot="table-cell" {...props} />

/** A table that presents the same records as labelled cards on compact screens. */
function RecordList({ className, ...props }: React.ComponentProps<typeof Table>) {
  return <Table className={cn("record-list", className)} role="table" {...props} />
}

function RecordCell({ label, children, ...props }: React.ComponentProps<typeof TableCell> & { label: string }) {
  return <TableCell role="cell" {...props}><span className="record-label" aria-hidden="true">{label}</span>{children}</TableCell>
}

function TableCaption({ className, ...props }: React.ComponentProps<"caption">) {
  return <caption data-slot="table-caption" className={cn("caption-bottom pt-4 text-sm text-muted-foreground", className)} {...props} />
}

export { RecordList, RecordCell, Table, TableHeader, TableBody, TableFooter, TableHead, TableRow, TableCell, TableCaption }
