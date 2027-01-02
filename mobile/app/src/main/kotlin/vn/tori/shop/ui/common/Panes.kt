package vn.tori.shop.ui.common

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp

/** True when two columns fit beside each other with the person's text size. */
@Composable
fun isWide(width: Dp) = width / LocalDensity.current.fontScale.coerceAtLeast(1f) >= 840.dp

/** [lead] above [detail] on a phone. On a wide screen [lead] is a column of [leadWidth] beside it, and each scrolls by itself. */
@Composable
fun TwoPanes(
    modifier: Modifier = Modifier,
    leadWidth: Dp = 380.dp,
    leadAtEnd: Boolean = false,
    lead: @Composable ColumnScope.(wide: Boolean) -> Unit,
    detail: @Composable ColumnScope.(wide: Boolean) -> Unit,
) = BoxWithConstraints(modifier.fillMaxSize(), Alignment.TopCenter) {
    if (!isWide(maxWidth)) {
        Column(
            Modifier.widthIn(max = 640.dp).fillMaxSize().verticalScroll(rememberScrollState()).padding(16.dp),
            verticalArrangement = Arrangement.spacedBy(16.dp),
        ) {
            lead(false)
            detail(false)
        }
    } else {
        Row(Modifier.widthIn(max = 1200.dp).fillMaxSize().padding(horizontal = 24.dp), Arrangement.spacedBy(24.dp)) {
            @Composable
            fun Pane(width: Modifier, content: @Composable ColumnScope.(Boolean) -> Unit) = Column(
                width.verticalScroll(rememberScrollState()).padding(vertical = 16.dp),
                verticalArrangement = Arrangement.spacedBy(16.dp),
            ) { content(true) }
            if (!leadAtEnd) Pane(Modifier.width(leadWidth), lead)
            Pane(Modifier.weight(1f), detail)
            if (leadAtEnd) Pane(Modifier.width(leadWidth), lead)
        }
    }
}

/** One subject of a page, with its name as a heading for TalkBack. */
@Composable
fun Panel(title: Int? = null, modifier: Modifier = Modifier, content: @Composable ColumnScope.() -> Unit) = Surface(
    modifier.fillMaxWidth(),
    shape = MaterialTheme.shapes.large,
    border = BorderStroke(1.dp, MaterialTheme.colorScheme.outlineVariant),
) {
    Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
        title?.let { Text(stringResource(it), Modifier.semantics { heading() }, style = MaterialTheme.typography.titleMedium) }
        content()
    }
}
