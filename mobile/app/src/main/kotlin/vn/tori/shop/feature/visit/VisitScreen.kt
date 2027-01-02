package vn.tori.shop.feature.visit

import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.material3.TopAppBar
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import vn.tori.shop.R
import vn.tori.shop.data.api.Booking
import vn.tori.shop.data.api.Load
import vn.tori.shop.data.optionText
import vn.tori.shop.data.visitOf
import vn.tori.shop.ui.common.BackButton
import vn.tori.shop.ui.common.Centred
import vn.tori.shop.ui.common.ErrorWithRetry
import vn.tori.shop.ui.common.Loading
import vn.tori.shop.ui.common.PageTitle
import vn.tori.shop.ui.common.Panel
import vn.tori.shop.ui.common.Soft
import vn.tori.shop.ui.common.TwoPanes
import vn.tori.shop.ui.common.isVietnamese
import vn.tori.shop.ui.common.pageBar
import vn.tori.shop.ui.common.shopTime
import vn.tori.shop.ui.common.stateText

/** One booking at a store. Moving and cancelling it is the shop's own page; [reminder] stands below a visit still to come. */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun VisitScreen(state: Load<Booking>, onBack: () -> Unit, onRefresh: () -> Unit, onOpenPage: () -> Unit, reminder: @Composable () -> Unit) {
    val vi = isVietnamese()
    Scaffold(
        topBar = {
            TopAppBar(title = { PageTitle(stringResource(R.string.visit)) }, navigationIcon = { BackButton(onBack) }, colors = pageBar())
        },
    ) { padding ->
        when (state) {
            Load.Loading -> Centred(Modifier.padding(padding)) { Loading() }
            is Load.Failed -> ErrorWithRetry(state.error, onRefresh, Modifier.padding(padding), R.string.visit_missing)
            is Load.Ready -> {
                val booking = state.data
                TwoPanes(
                    Modifier.padding(padding),
                    leadWidth = 480.dp,
                    lead = {
                        Panel {
                            Text(
                                shopTime(booking.startsAt, vi), Modifier.semantics { heading() }, style = MaterialTheme.typography.headlineMedium,
                            )
                            Soft(stringResource(R.string.visit_zone))
                            Text(if (vi) booking.storeVi else booking.storeEn, style = MaterialTheme.typography.titleMedium)
                            Text(
                                stateText(booking.state), Modifier.semantics { liveRegion = LiveRegionMode.Polite }, MaterialTheme.colorScheme.primary,
                                style = MaterialTheme.typography.titleMedium,
                            )
                            val visit = visitOf(booking)
                            Text(if (vi) visit.title.vi else visit.title.en)
                            optionText(booking.visit.orEmpty().filterKeys { it == "size" || it == "finish" }, vi).takeIf { it.isNotEmpty() }?.let { Soft(it) }
                            if (booking.serviceCode == "test-ride" || booking.serviceCode == "repair-assessment") Soft(stringResource(R.string.visit_free))
                        }
                    },
                    detail = {
                        if (booking.state == "booked") Panel {
                            reminder()
                            OutlinedButton(onOpenPage, Modifier.fillMaxWidth()) { Text(stringResource(R.string.visit_change)) }
                        }
                    },
                )
            }
        }
    }
}
