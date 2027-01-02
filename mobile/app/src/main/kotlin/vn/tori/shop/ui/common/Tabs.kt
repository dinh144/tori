package vn.tori.shop.ui.common

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.TextAutoSize
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Icon
import androidx.compose.material3.LocalTextStyle
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.NavigationBar
import androidx.compose.material3.NavigationRail
import androidx.compose.material3.NavigationRailItem
import androidx.compose.material3.NavigationBarItem
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import vn.tori.shop.R

enum class Tab(val icon: Int, val label: Int) {
    BIKES(R.drawable.ic_bike, R.string.bikes),
    GEAR(R.drawable.ic_gear, R.string.gear),
    WORKSHOP(R.drawable.ic_workshop, R.string.workshop_tab),
    CART(R.drawable.ic_cart, R.string.cart),
    ACCOUNT(R.drawable.ic_account, R.string.account),
}

/** The bar at the bottom of the main pages. */
@Composable
fun Tabs(selected: Tab, inCart: Int, onSelect: (Tab) -> Unit) {
    NavigationBar(containerColor = MaterialTheme.colorScheme.surface) {
        Tab.entries.forEach { tab ->
            NavigationBarItem(
                selected = tab == selected,
                onClick = { onSelect(tab) },
                // The words below already name it.
                icon = { Icon(painterResource(tab.icon), contentDescription = null) },
                label = {
                    Text(
                        tabLabel(tab, inCart),
                        textAlign = TextAlign.Center,
                        maxLines = 1,
                        overflow = TextOverflow.Ellipsis,
                        autoSize = TextAutoSize.StepBased(minFontSize = 10.sp, maxFontSize = LocalTextStyle.current.fontSize),
                    )
                },
            )
        }
    }
}

@Composable
fun TabRail(selected: Tab, inCart: Int, onSelect: (Tab) -> Unit) {
    NavigationRail(containerColor = MaterialTheme.colorScheme.surface) {
        Column(
            Modifier.verticalScroll(rememberScrollState()),
            verticalArrangement = Arrangement.spacedBy(4.dp),
            horizontalAlignment = Alignment.CenterHorizontally,
        ) {
            Tab.entries.forEach { tab ->
                NavigationRailItem(
                    selected = tab == selected,
                    onClick = { onSelect(tab) },
                    icon = { Icon(painterResource(tab.icon), contentDescription = null) },
                    label = { Text(tabLabel(tab, inCart), textAlign = TextAlign.Center) },
                )
            }
        }
    }
}

@Composable
private fun tabLabel(tab: Tab, inCart: Int) =
    if (tab == Tab.CART && inCart > 0) stringResource(R.string.cart_count, inCart) else stringResource(tab.label)
