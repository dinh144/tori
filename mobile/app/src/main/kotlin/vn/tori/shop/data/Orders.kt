package vn.tori.shop.data

import vn.tori.shop.data.api.OrderDetail
import vn.tori.shop.data.api.Shipment
import vn.tori.shop.data.api.WarrantyTerm

/** One thing the customer bought; numbered when the order has more of the same. */
fun unitName(order: OrderDetail, unitId: String, vi: Boolean): String {
    val line = order.units.find { it.id == unitId }?.let { unit -> order.lines.find { it.id == unit.lineId } } ?: return unitId
    val same = order.units.filter { it.lineId == line.id }
    val number = if (same.size > 1) "${if (vi) "món" else "item"} ${same.indexOfFirst { it.id == unitId } + 1}" else ""
    return listOf(line.name, optionText(line.options, vi), number).filter(String::isNotEmpty).joinToString(" · ")
}

/** What a parcel holds, for an order with more than one. */
fun goodsIn(order: OrderDetail, parcel: Shipment, vi: Boolean): String = order.lines.mapNotNull { line ->
    // Goods given back or swapped keep their parcel; a cancelled parcel lists what it held.
    val count = order.units.count { it.lineId == line.id && it.shipmentId == parcel.id && (it.disposition == "active" || parcel.status == "cancelled") }
    if (count == 0) null else "$count × " + listOf(line.name, optionText(line.options, vi)).filter(String::isNotEmpty).joinToString(" · ")
}.joinToString()

/** A term without an end: "lifetime", unlike an end the shop does not know. */
val WarrantyTerm.lifetime get() = term.isString
