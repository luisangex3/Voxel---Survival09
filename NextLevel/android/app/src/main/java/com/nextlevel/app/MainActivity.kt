package com.nextlevel.app

import android.content.Intent
import android.net.Uri
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.compose.animation.AnimatedContent
import androidx.compose.animation.AnimatedVisibility
import androidx.compose.animation.scaleIn
import androidx.compose.animation.scaleOut
import androidx.compose.animation.slideInVertically
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.animation.togetherWith
import androidx.compose.animation.core.FastOutSlowInEasing
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.animation.core.tween
import androidx.compose.animation.core.RepeatMode
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.interaction.collectIsPressedAsState
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.scale
import androidx.compose.ui.draw.shadow
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalClipboardManager
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import kotlinx.coroutines.launch
import java.util.Locale

private val Navy = Color(0xFF0B1220)
private val Panel = Color(0xFF151F2E)
private val Panel2 = Color(0xFF1C2A3B)
private val Blue = Color(0xFF3978F6)
private val BlueLight = Color(0xFF75A0FF)
private val Cyan = Color(0xFF58D6C5)
private val TextMain = Color(0xFFF4F8FF)
private val TextMuted = Color(0xFFA7B4C5)
private val Green = Color(0xFF40D9A1)
private val BorderBlue = Color(0xFF29384B)

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val session = SessionStore(this)
        setContent { NextLevelApp(session) }
    }
}

private enum class MainTab(val label: String) { HOME("Tienda"), FAVORITES("Favoritos"), ORDERS("Historial"), REFERRALS("Referidos"), HELP("Ayuda"), PROFILE("Perfil") }

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun NextLevelApp(session: SessionStore) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    val drawerState = rememberDrawerState(initialValue = DrawerValue.Closed)
    val favoritesStore = remember(context) { FavoritesStore(context) }
    var favoriteIds by remember { mutableStateOf(favoritesStore.load()) }
    var repeatPurchase by remember { mutableStateOf<PaymentItem?>(null) }
    var selectedTab by remember { mutableStateOf(MainTab.HOME) }
    var products by remember { mutableStateOf<List<GameProduct>>(emptyList()) }
    var paymentConfig by remember { mutableStateOf(PaymentConfig(BuildConfig.CUBACEL_RECEIVER_NUMBER, "Saldo móvil Cubacel", false, BuildConfig.WHATSAPP_NUMBER)) }
    var loadingProducts by remember { mutableStateOf(true) }
    var catalogueError by remember { mutableStateOf<String?>(null) }
    var selectedProduct by remember { mutableStateOf<GameProduct?>(null) }
    var signedIn by remember { mutableStateOf(!session.token().isNullOrBlank()) }
    var toastMessage by remember { mutableStateOf<String?>(null) }
    val snackbarHostState = remember { SnackbarHostState() }

    fun toggleFavorite(productId: String) {
        favoriteIds = favoritesStore.toggle(productId)
    }

    fun refreshCatalog() {
        scope.launch {
            loadingProducts = true
            try {
                products = ApiClient.getProducts()
                catalogueError = if (products.isEmpty()) "La tienda no tiene productos disponibles ahora." else null
            } catch (e: Exception) {
                catalogueError = "No pudimos actualizar los productos. Comprueba tu conexión e inténtalo de nuevo."
            } finally { loadingProducts = false }
        }
    }

    LaunchedEffect(Unit) {
        refreshCatalog()
        try { paymentConfig = ApiClient.getPaymentConfig() } catch (_: Exception) { }
    }
    LaunchedEffect(toastMessage) {
        toastMessage?.let { snackbarHostState.showSnackbar(it); toastMessage = null }
    }

    MaterialTheme(colorScheme = darkColorScheme(
        primary = Blue, secondary = Cyan, background = Navy, surface = Panel,
        onPrimary = Color.White, onBackground = TextMain, onSurface = TextMain
    )) {
        ModalNavigationDrawer(
            drawerState = drawerState,
            gesturesEnabled = selectedProduct == null,
            drawerContent = {
                ModalDrawerSheet(
                    drawerContainerColor = Panel,
                    drawerContentColor = TextMain,
                    drawerShape = RoundedCornerShape(topEnd = 24.dp, bottomEnd = 24.dp)
                ) {
                    Column(Modifier.fillMaxWidth().padding(20.dp)) {
                        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                            BrandMark(48)
                            Column(verticalArrangement = Arrangement.spacedBy(2.dp)) {
                                Text("NEXTLEVEL", color = TextMain, fontSize = 17.sp, fontWeight = FontWeight.Black, letterSpacing = 1.3.sp)
                                Text("TIENDA DIGITAL", color = Cyan, fontSize = 9.sp, fontWeight = FontWeight.Bold, letterSpacing = 1.2.sp)
                            }
                        }
                        Spacer(Modifier.height(18.dp))
                        Surface(color = Panel2, shape = RoundedCornerShape(15.dp), modifier = Modifier.fillMaxWidth()) {
                            Row(
                                Modifier.padding(13.dp),
                                verticalAlignment = Alignment.CenterVertically,
                                horizontalArrangement = Arrangement.spacedBy(10.dp)
                            ) {
                                Icon(
                                    if (signedIn) Icons.Outlined.VerifiedUser else Icons.Outlined.AccountCircle,
                                    contentDescription = null,
                                    tint = Cyan,
                                    modifier = Modifier.size(23.dp)
                                )
                                Column(verticalArrangement = Arrangement.spacedBy(2.dp)) {
                                    Text(
                                        if (signedIn) "Cuenta conectada" else "Bienvenido",
                                        color = TextMain,
                                        fontWeight = FontWeight.SemiBold,
                                        fontSize = 12.sp
                                    )
                                    Text(
                                        if (signedIn) "Tus pedidos están sincronizados" else "Inicia sesión para guardar tus pedidos",
                                        color = TextMuted,
                                        fontSize = 9.sp
                                    )
                                }
                            }
                        }
                    }
                    HorizontalDivider(color = BorderBlue)
                    Spacer(Modifier.height(8.dp))
                    MainTab.entries.forEach { tab ->
                        NavigationDrawerItem(
                            label = { Text(tab.label, fontWeight = if (selectedTab == tab) FontWeight.Bold else FontWeight.Medium) },
                            selected = selectedTab == tab,
                            onClick = {
                                selectedTab = tab
                                selectedProduct = null
                                scope.launch { drawerState.close() }
                            },
                            icon = {
                                Icon(
                                    when (tab) {
                                        MainTab.HOME -> Icons.Outlined.Storefront
                                        MainTab.FAVORITES -> Icons.Outlined.FavoriteBorder
                                        MainTab.ORDERS -> Icons.Outlined.ReceiptLong
                                        MainTab.REFERRALS -> Icons.Outlined.CardGiftcard
                                        MainTab.HELP -> Icons.Outlined.HelpOutline
                                        MainTab.PROFILE -> Icons.Outlined.AccountCircle
                                    },
                                    contentDescription = tab.label
                                )
                            },
                            modifier = Modifier.padding(horizontal = 12.dp, vertical = 3.dp),
                            colors = NavigationDrawerItemDefaults.colors(
                                selectedContainerColor = Color(0xFF243D5C),
                                selectedIconColor = Cyan,
                                selectedTextColor = TextMain,
                                unselectedIconColor = TextMuted,
                                unselectedTextColor = TextMuted
                            ),
                            shape = RoundedCornerShape(14.dp)
                        )
                    }
                    Spacer(Modifier.weight(1f))
                    HorizontalDivider(color = BorderBlue)
                    NavigationDrawerItem(
                        label = { Text("Ayuda y soporte") },
                        selected = false,
                        onClick = {
                            scope.launch { drawerState.close() }
                            openSupport(context) { toastMessage = it }
                        },
                        icon = { Icon(Icons.Outlined.SupportAgent, contentDescription = null) },
                        modifier = Modifier.padding(horizontal = 12.dp, vertical = 8.dp),
                        colors = NavigationDrawerItemDefaults.colors(
                            unselectedIconColor = TextMuted,
                            unselectedTextColor = TextMain
                        ),
                        shape = RoundedCornerShape(14.dp)
                    )
                    Text(
                        "NextLevel • Tienda digital",
                        color = TextMuted,
                        fontSize = 9.sp,
                        modifier = Modifier.padding(start = 28.dp, top = 4.dp, bottom = 20.dp)
                    )
                }
            }
        ) {
            Scaffold(
                containerColor = Navy,
                snackbarHost = { SnackbarHost(snackbarHostState) },
                topBar = {
                    TopAppBar(
                        title = {
                            Column(verticalArrangement = Arrangement.spacedBy(1.dp)) {
                                Text(
                                    if (selectedProduct != null) "Detalle del producto" else "NEXTLEVEL",
                                    color = TextMain,
                                    fontWeight = FontWeight.ExtraBold,
                                    fontSize = 16.sp,
                                    letterSpacing = .8.sp
                                )
                                Text(
                                    if (selectedProduct != null) "Revisa los detalles de tu recarga" else selectedTab.label,
                                    color = TextMuted,
                                    fontSize = 10.sp
                                )
                            }
                        },
                        navigationIcon = {
                            IconButton(onClick = { scope.launch { drawerState.open() } }) {
                                Icon(Icons.Outlined.Menu, contentDescription = "Abrir menú", tint = TextMain)
                            }
                        },
                        actions = {
                            IconButton(onClick = { openSupport(context) { toastMessage = it } }) {
                                Icon(Icons.Outlined.SupportAgent, contentDescription = "Ayuda y soporte", tint = Cyan)
                            }
                        },
                        colors = TopAppBarDefaults.topAppBarColors(
                            containerColor = Navy,
                            titleContentColor = TextMain,
                            navigationIconContentColor = TextMain,
                            actionIconContentColor = Cyan
                        )
                    )
                }
            ) { padding ->
                Box(Modifier.fillMaxSize().padding(padding)) {
                    AnimatedContent(
                        targetState = selectedProduct,
                        transitionSpec = { (fadeIn(tween(220)) + scaleIn(initialScale = 0.985f, animationSpec = tween(220))) togetherWith (fadeOut(tween(140)) + scaleOut(targetScale = 0.985f, animationSpec = tween(140))) },
                        label = "nextlevel-navigation"
                    ) { product ->
                        if (product != null) {
                            ProductDetailScreen(
                                product = product, token = session.token(), paymentConfig = paymentConfig,
                                initialPlayerId = repeatPurchase?.playerId.orEmpty(),
                                initialZoneId = repeatPurchase?.zoneId.orEmpty(),
                                onBack = { selectedProduct = null; repeatPurchase = null },
                                onSupport = { openSupport(context) { toastMessage = it } },
                                onPaymentCreated = { selectedProduct = null; repeatPurchase = null; selectedTab = MainTab.ORDERS; toastMessage = "Solicitud guardada. El pago está pendiente de revisión." },
                                onMessage = { toastMessage = it }
                            )
                        } else when (selectedTab) {
                            MainTab.HOME -> HomeScreen(
                                products = products, loading = loadingProducts, error = catalogueError,
                                favoriteIds = favoriteIds,
                                onToggleFavorite = { toggleFavorite(it.productId) },
                                onProduct = { repeatPurchase = null; selectedProduct = it }, onRefresh = { refreshCatalog() },
                                onSupport = { openSupport(context) { toastMessage = it } },
                                onMessage = { toastMessage = it }
                            )
                            MainTab.FAVORITES -> FavoritesScreen(
                                products = products.filter { it.productId in favoriteIds },
                                favoriteIds = favoriteIds,
                                onToggleFavorite = { toggleFavorite(it.productId) },
                                onProduct = { repeatPurchase = null; selectedProduct = it }
                            )
                            MainTab.ORDERS -> OrdersScreen(
                                token = session.token(),
                                signedIn = signedIn,
                                products = products,
                                onLogin = { selectedTab = MainTab.PROFILE },
                                onRepeat = { payment ->
                                    val product = products.firstOrNull { it.productId == payment.productId && it.available }
                                    if (product == null) {
                                        toastMessage = "Este producto ya no está disponible. Actualiza la tienda."
                                    } else {
                                        repeatPurchase = payment
                                        selectedProduct = product
                                    }
                                }
                            )
                            MainTab.REFERRALS -> ReferralsScreen(session.token(), signedIn, onLogin = { selectedTab = MainTab.PROFILE }, onMessage = { toastMessage = it })
                            MainTab.HELP -> HelpScreen(onSupport = { openSupport(context) { toastMessage = it } })
                            MainTab.PROFILE -> ProfileScreen(
                                session = session, signedIn = signedIn,
                                onSignedIn = { signedIn = true; toastMessage = "Sesión iniciada correctamente." },
                                onLogout = { session.clear(); signedIn = false; toastMessage = "Sesión cerrada." }
                            )
                        }
                    }
                }
            }
        }
    }
}

@Composable
private fun HomeScreen(
    products: List<GameProduct>, loading: Boolean, error: String?,
    favoriteIds: Set<String>, onToggleFavorite: (GameProduct) -> Unit,
    onProduct: (GameProduct) -> Unit, onRefresh: () -> Unit, onSupport: () -> Unit, onMessage: (String) -> Unit
) {
    var search by remember { mutableStateOf("") }
    var filter by remember { mutableStateOf("TODOS") }
    var selectedGame by remember { mutableStateOf("Todos") }
    val games = remember(products) { listOf("Todos") + products.map { it.gameName }.distinct().sorted() }
    val filtered = remember(products, search, filter, selectedGame) {
        products.filter { p ->
            val q = search.trim().lowercase(Locale.ROOT)
            val matchesSearch = q.isBlank() || "${p.name} ${p.gameName} ${p.region}".lowercase(Locale.ROOT).contains(q)
            val matchesType = filter == "TODOS" || (filter == "GIFT_CARD" && p.type == "GIFT_CARD") || (filter == "RECARGAS" && p.type != "GIFT_CARD")
            val matchesGame = selectedGame == "Todos" || p.gameName == selectedGame
            matchesSearch && matchesType && matchesGame
        }
    }

    LazyColumn(
        modifier = Modifier.fillMaxSize(),
        contentPadding = PaddingValues(start = 17.dp, end = 17.dp, top = 14.dp, bottom = 24.dp),
        verticalArrangement = Arrangement.spacedBy(16.dp)
    ) {
        item {
            Box(
                Modifier.fillMaxWidth().clip(RoundedCornerShape(28.dp))
                    .background(Brush.linearGradient(listOf(Color(0xFF1769C8), Color(0xFF123D78), Color(0xFF091D39))))
                    .border(1.dp, Color(0xFF347EC5), RoundedCornerShape(28.dp)).padding(19.dp)
            ) {
                Box(
                    Modifier.align(Alignment.CenterEnd).offset(x = 17.dp, y = 8.dp)
                        .size(122.dp).clip(CircleShape)
                        .background(Brush.radialGradient(listOf(Color(0x553DE5FF), Color(0x001D70D2))))
                )
                Box(
                    Modifier.align(Alignment.CenterEnd).padding(end = 8.dp).size(80.dp)
                        .clip(RoundedCornerShape(25.dp))
                        .background(Brush.linearGradient(listOf(Color(0x5539DDF7), Color(0x332C72D9))))
                        .border(1.dp, Color(0x5545D8FF), RoundedCornerShape(25.dp)),
                    contentAlignment = Alignment.Center
                ) {
                    Icon(Icons.Outlined.SportsEsports, null, tint = Color.White, modifier = Modifier.size(43.dp))
                }
                Column(Modifier.fillMaxWidth(.78f), verticalArrangement = Arrangement.spacedBy(9.dp)) {
                    Surface(color = Color(0x332FE0F6), shape = CircleShape) {
                        Row(Modifier.padding(horizontal = 10.dp, vertical = 6.dp), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                            Icon(Icons.Outlined.Bolt, null, tint = Cyan, modifier = Modifier.size(14.dp))
                            Text("TIENDA NEXTLEVEL", color = Cyan, fontSize = 9.sp, fontWeight = FontWeight.Bold, letterSpacing = 1.3.sp)
                        }
                    }
                    Text("Tu próxima\nvictoria empieza aquí.", color = TextMain, fontSize = 23.sp, lineHeight = 27.sp, fontWeight = FontWeight.ExtraBold)
                    Text("Recargas, monedas y tarjetas digitales para tus juegos favoritos.", color = Color(0xFFD5E9FF), fontSize = 10.sp, lineHeight = 15.sp)
                    Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                        Icon(Icons.Outlined.Verified, null, tint = Green, modifier = Modifier.size(14.dp))
                        Text("Atención para tus juegos favoritos", color = Color.White, fontSize = 9.sp, fontWeight = FontWeight.SemiBold)
                    }
                }
            }
        }
        item {
            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(9.dp)) {
                MiniStat("${products.map { it.gameId }.distinct().size}", "Juegos", Icons.Outlined.SportsEsports, Modifier.weight(1f))
                MiniStat("${products.size}", "Productos", Icons.Outlined.Inventory2, Modifier.weight(1f))
                MiniStat("Ayuda", "Soporte", Icons.Outlined.SupportAgent, Modifier.weight(1f))
            }
        }
        item {
            OutlinedTextField(
                value = search, onValueChange = { search = it }, modifier = Modifier.fillMaxWidth(),
                placeholder = { Text("Buscar juego o producto…", color = TextMuted) },
                leadingIcon = { Icon(Icons.Outlined.Search, null, tint = Cyan) },
                trailingIcon = { if (search.isNotBlank()) IconButton(onClick = { search = "" }) { Icon(Icons.Outlined.Close, null) } },
                singleLine = true, shape = RoundedCornerShape(17.dp), colors = fieldColors()
            )
        }
        item {
            Row(Modifier.horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                FilterChip(selected = filter == "TODOS", onClick = { filter = "TODOS" }, label = { Text("Todos") })
                FilterChip(selected = filter == "RECARGAS", onClick = { filter = "RECARGAS" }, label = { Text("Recargas") }, leadingIcon = { Icon(Icons.Outlined.Bolt, null, modifier = Modifier.size(15.dp)) })
                FilterChip(selected = filter == "GIFT_CARD", onClick = { filter = "GIFT_CARD" }, label = { Text("Gift Cards") }, leadingIcon = { Icon(Icons.Outlined.CardGiftcard, null, modifier = Modifier.size(15.dp)) })
            }
        }
        item {
            Column(verticalArrangement = Arrangement.spacedBy(7.dp)) {
                Text("Explorar juegos", color = TextMain, fontWeight = FontWeight.Bold, fontSize = 16.sp)
                Row(Modifier.horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(7.dp)) {
                    games.forEach { game ->
                        FilterChip(selected = selectedGame == game, onClick = { selectedGame = game }, label = { Text(game, maxLines = 1) })
                    }
                }
            }
        }
        item {
            Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.SpaceBetween) {
                Column(verticalArrangement = Arrangement.spacedBy(2.dp)) {
                    Text("Productos disponibles", color = TextMain, fontSize = 17.sp, fontWeight = FontWeight.ExtraBold)
                    Text("Consulta el precio final antes de solicitar tu recarga.", color = TextMuted, fontSize = 10.sp)
                }
                TextButton(onClick = onRefresh) { Icon(Icons.Outlined.Refresh, null, modifier = Modifier.size(15.dp)); Spacer(Modifier.width(4.dp)); Text("Actualizar", fontSize = 10.sp) }
            }
        }
        if (loading) {
            item { Box(Modifier.fillMaxWidth().padding(30.dp), contentAlignment = Alignment.Center) { CircularProgressIndicator(color = Cyan) } }
        } else if (filtered.isEmpty()) {
            item { EmptyState("No encontramos productos", error ?: "Prueba otra búsqueda o actualiza el catálogo.", Icons.Outlined.Search, "Actualizar catálogo", onRefresh) }
        } else {
            items(filtered, key = { it.productId }, contentType = { "product" }) { product ->
                ProductCard(
                    product = product,
                    isFavorite = product.productId in favoriteIds,
                    onFavoriteClick = { onToggleFavorite(product) },
                    onClick = { onProduct(product) }
                )
            }
        }
        item {
            Surface(color = Color(0xFF0F2944), shape = RoundedCornerShape(18.dp), modifier = Modifier.fillMaxWidth()) {
                Row(Modifier.padding(14.dp), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(11.dp)) {
                    Icon(Icons.Outlined.AccountBalanceWallet, null, tint = Cyan, modifier = Modifier.size(25.dp))
                    Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(2.dp)) {
                        Text("Pago con saldo móvil", color = TextMain, fontWeight = FontWeight.Bold, fontSize = 12.sp)
                        Text("Las solicitudes quedan registradas en tu historial.", color = TextMuted, fontSize = 10.sp)
                    }
                    Icon(Icons.Outlined.ChevronRight, null, tint = TextMuted)
                }
            }
        }
        item { Text("La disponibilidad puede cambiar. Revisa el ID del jugador y el importe antes de enviar tu solicitud. La entrega comienza cuando se confirma el pago.", color = TextMuted, fontSize = 9.sp, lineHeight = 14.sp) }
    }
}

@Composable
private fun FavoritesScreen(
    products: List<GameProduct>,
    favoriteIds: Set<String>,
    onToggleFavorite: (GameProduct) -> Unit,
    onProduct: (GameProduct) -> Unit
) {
    Column(Modifier.fillMaxSize().padding(horizontal = 17.dp, vertical = 14.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
        SectionHeading("Mis favoritos", "Tus recargas guardadas para encontrarlas rápido", Icons.Outlined.FavoriteBorder)
        if (products.isEmpty()) {
            EmptyState(
                "Todavía no guardaste productos",
                "Pulsa el corazón de cualquier producto en la tienda. Lo encontrarás aquí la próxima vez.",
                Icons.Outlined.FavoriteBorder
            )
        } else {
            Text(
                "${products.size} producto(s) guardado(s) en este dispositivo",
                color = TextMuted,
                fontSize = 10.sp
            )
            LazyColumn(
                modifier = Modifier.weight(1f),
                verticalArrangement = Arrangement.spacedBy(10.dp),
                contentPadding = PaddingValues(bottom = 24.dp)
            ) {
                items(products, key = { it.productId }, contentType = { "favorite-product" }) { product ->
                    ProductCard(
                        product = product,
                        isFavorite = product.productId in favoriteIds,
                        onFavoriteClick = { onToggleFavorite(product) },
                        onClick = { onProduct(product) }
                    )
                }
            }
        }
        Text(
            "Los favoritos se guardan en este teléfono. La sincronización entre dispositivos estará disponible al conectar tu cuenta con Firebase.",
            color = TextMuted,
            fontSize = 9.sp,
            lineHeight = 14.sp
        )
    }
}

@Composable
private fun ProductCard(product: GameProduct, isFavorite: Boolean, onFavoriteClick: () -> Unit, onClick: () -> Unit) {
    Surface(
        color = Panel,
        shape = RoundedCornerShape(18.dp),
        border = BorderStroke(1.dp, BorderBlue),
        modifier = Modifier.fillMaxWidth().clickable(enabled = product.available, onClick = onClick)
    ) {
        Row(Modifier.padding(14.dp), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(12.dp)) {
            Box(
                Modifier.size(55.dp).clip(RoundedCornerShape(17.dp))
                    .background(Brush.linearGradient(listOf(Color(0xFF277DD7), Color(0xFF112F59))))
                    .border(1.dp, Color(0x553C9BEE), RoundedCornerShape(17.dp)),
                contentAlignment = Alignment.Center
            ) {
                Icon(productIcon(product), null, tint = Color.White, modifier = Modifier.size(28.dp))
            }
            Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                Text(product.name, color = TextMain, fontWeight = FontWeight.Bold, fontSize = 13.sp, maxLines = 1, overflow = TextOverflow.Ellipsis)
                Text(product.gameName + if (product.region.isNotBlank()) "  •  ${product.region}" else "", color = TextMuted, fontSize = 9.sp, maxLines = 1, overflow = TextOverflow.Ellipsis)
                Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(5.dp)) {
                    Box(Modifier.size(6.dp).clip(CircleShape).background(if (product.available) Green else Color(0xFFFF7777)))
                    Text(if (product.type == "GIFT_CARD") "TARJETA DIGITAL" else if (product.available) "DISPONIBLE" else "AGOTADO", color = if (product.available) Green else Color(0xFFFF8888), fontSize = 8.sp, fontWeight = FontWeight.Bold, letterSpacing = .6.sp)
                }
            }
            Column(horizontalAlignment = Alignment.End, verticalArrangement = Arrangement.spacedBy(3.dp)) {
                Text(formatPrice(product.sellPrice, product.currency), color = Cyan, fontWeight = FontWeight.ExtraBold, fontSize = 14.sp)
                Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(2.dp)) {
                    IconButton(onClick = onFavoriteClick, modifier = Modifier.size(34.dp)) {
                        Icon(
                            if (isFavorite) Icons.Outlined.Favorite else Icons.Outlined.FavoriteBorder,
                            contentDescription = if (isFavorite) "Quitar de favoritos" else "Guardar en favoritos",
                            tint = if (isFavorite) Color(0xFFFF7B8A) else TextMuted,
                            modifier = Modifier.size(18.dp)
                        )
                    }
                    Surface(color = Color(0xFF1B5792), shape = CircleShape) {
                        Icon(Icons.Outlined.ArrowForward, null, tint = Color.White, modifier = Modifier.padding(5.dp).size(14.dp))
                    }
                }
            }
        }
    }
}

@Composable
private fun ProductDetailScreen(
    product: GameProduct, token: String?, paymentConfig: PaymentConfig,
    initialPlayerId: String = "", initialZoneId: String = "",
    onBack: () -> Unit, onSupport: () -> Unit, onPaymentCreated: () -> Unit, onMessage: (String) -> Unit
) {
    var playerId by remember(product.productId, initialPlayerId) { mutableStateOf(initialPlayerId) }
    var zoneId by remember(product.productId, initialZoneId) { mutableStateOf(initialZoneId) }
    var payerPhone by remember { mutableStateOf("") }
    var transferReference by remember { mutableStateOf("") }
    var validating by remember { mutableStateOf(false) }
    var submitting by remember { mutableStateOf(false) }
    var validation by remember { mutableStateOf<PlayerValidation?>(null) }
    var acceptUnverified by remember { mutableStateOf(false) }
    val scope = rememberCoroutineScope()
    val canContinue = !product.requiresPlayerId || validation?.status == "VALID" || (validation?.status == "UNAVAILABLE" && acceptUnverified)

    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(17.dp), verticalArrangement = Arrangement.spacedBy(14.dp)) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            IconButton(onClick = onBack) { Icon(Icons.Outlined.ArrowBack, "Volver", tint = TextMain) }
            Column {
                Text("Confirmar producto", color = TextMain, fontWeight = FontWeight.Bold, fontSize = 17.sp)
                Text(product.gameName, color = TextMuted, fontSize = 10.sp)
            }
        }
        Surface(color = Panel, shape = RoundedCornerShape(23.dp), border = BorderStroke(1.dp, BorderBlue)) {
            Column(Modifier.fillMaxWidth().padding(18.dp), verticalArrangement = Arrangement.spacedBy(11.dp)) {
                Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                    Box(Modifier.size(49.dp).clip(RoundedCornerShape(15.dp)).background(Brush.linearGradient(listOf(Blue, Color(0xFF113A70)))), contentAlignment = Alignment.Center) { Icon(productIcon(product), null, tint = Cyan, modifier = Modifier.size(26.dp)) }
                    Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(3.dp)) {
                        Text(product.name, color = TextMain, fontSize = 17.sp, fontWeight = FontWeight.ExtraBold)
                        Text(product.gameName + if (product.region.isNotBlank()) " · ${product.region}" else "", color = TextMuted, fontSize = 10.sp)
                    }
                }
                HorizontalDivider(color = BorderBlue)
                Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween, verticalAlignment = Alignment.CenterVertically) {
                    Column(verticalArrangement = Arrangement.spacedBy(2.dp)) {
                        Text("PRECIO FINAL", color = TextMuted, fontSize = 9.sp, fontWeight = FontWeight.Bold, letterSpacing = 1.sp)
                        Text("El importe que ves es el total de tu compra.", color = TextMuted, fontSize = 9.sp)
                    }
                    Text(formatPrice(product.sellPrice, product.currency), color = Cyan, fontWeight = FontWeight.Black, fontSize = 23.sp)
                }
            }
        }

        if (product.requiresPlayerId) {
            SectionHeading("Datos del jugador", "Comprueba la cuenta antes de pagar", Icons.Outlined.PersonSearch)
            if (initialPlayerId.isNotBlank()) {
                Surface(color = Panel2, shape = RoundedCornerShape(12.dp)) {
                    Row(Modifier.fillMaxWidth().padding(11.dp), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        Icon(Icons.Outlined.History, null, tint = Cyan)
                        Text("Recuperamos el ID de una compra anterior. Comprueba que sigue siendo correcto.", color = TextMuted, fontSize = 10.sp, lineHeight = 14.sp)
                    }
                }
            }
            OutlinedTextField(
                value = playerId, onValueChange = { playerId = it.filter(Char::isDigit); validation = null; acceptUnverified = false },
                modifier = Modifier.fillMaxWidth(), label = { Text("ID de jugador") }, placeholder = { Text("Introduce tu Player ID") },
                leadingIcon = { Icon(Icons.Outlined.Badge, null) }, singleLine = true,
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number), colors = fieldColors()
            )
            if (product.requiresZoneId) {
                OutlinedTextField(value = zoneId, onValueChange = { zoneId = it; validation = null }, modifier = Modifier.fillMaxWidth(), label = { Text("Zona / servidor") }, colors = fieldColors())
            }
            GradientActionButton(
                text = if (validating) "Verificando jugador…" else "Verificar ID de jugador",
                icon = Icons.Outlined.VerifiedUser,
                enabled = !validating,
                loading = validating,
                onClick = {
                    if (token.isNullOrBlank()) { onMessage("Inicia sesión desde Perfil antes de continuar."); return@GradientActionButton }
                    if (playerId.length < 5) { onMessage("Comprueba que el ID esté completo."); return@GradientActionButton }
                    scope.launch {
                        validating = true
                        try { validation = ApiClient.validatePlayer(token, product.productId, playerId, zoneId.ifBlank { null }) }
                        catch (e: Exception) { onMessage(e.message ?: "No se pudo validar el ID.") }
                        finally { validating = false }
                    }
                }
            )
            validation?.let { result ->
                Surface(color = if (result.status == "VALID") Color(0xFF103E3B) else Panel2, shape = RoundedCornerShape(13.dp)) {
                    Row(Modifier.fillMaxWidth().padding(12.dp), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(9.dp)) {
                        Icon(if (result.status == "VALID") Icons.Outlined.CheckCircle else Icons.Outlined.Info, null, tint = if (result.status == "VALID") Green else Cyan)
                        Column(Modifier.weight(1f)) {
                            Text(if (result.status == "VALID") "Jugador verificado" else "Verificación: ${result.status}", color = TextMain, fontWeight = FontWeight.Bold, fontSize = 12.sp)
                            Text(result.nickname ?: result.message, color = TextMuted, fontSize = 10.sp)
                        }
                    }
                }
                if (result.status == "UNAVAILABLE") {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Checkbox(checked = acceptUnverified, onCheckedChange = { acceptUnverified = it }, colors = CheckboxDefaults.colors(checkedColor = Cyan))
                        Text("He revisado mi ID y deseo continuar", color = TextMuted, fontSize = 10.sp)
                    }
                }
            }
        } else {
            SectionHeading("Producto digital", "Esta tarjeta se entrega como código", Icons.Outlined.CardGiftcard)
            Surface(color = Panel2, shape = RoundedCornerShape(14.dp)) {
                Row(Modifier.padding(13.dp), horizontalArrangement = Arrangement.spacedBy(9.dp), verticalAlignment = Alignment.CenterVertically) {
                    Icon(Icons.Outlined.Key, null, tint = Cyan)
                    Text("No necesitas introducir ID de jugador. El código aparecerá en los detalles del pedido después de la entrega.", color = TextMuted, fontSize = 10.sp, lineHeight = 15.sp)
                }
            }
        }

        SectionHeading("Paga con saldo", "Único método de pago disponible", Icons.Outlined.AccountBalanceWallet)
        Surface(color = Panel, shape = RoundedCornerShape(17.dp), border = BorderStroke(1.dp, BorderBlue)) {
            Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(9.dp)) {
                Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(9.dp)) {
                    Icon(Icons.Outlined.SimCard, null, tint = Cyan, modifier = Modifier.size(23.dp))
                    Column(Modifier.weight(1f)) {
                        Text(paymentConfig.label, color = TextMain, fontWeight = FontWeight.Bold, fontSize = 12.sp)
                        Text("Pago mediante transferencia de saldo móvil", color = TextMuted, fontSize = 9.sp)
                    }
                    StatusPill("SALDO")
                }
                HorizontalDivider(color = BorderBlue)
                Text("Número receptor", color = TextMuted, fontSize = 9.sp, fontWeight = FontWeight.Bold)
                val receiver = paymentConfig.receiverNumber.ifBlank { BuildConfig.CUBACEL_RECEIVER_NUMBER }
                Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.SpaceBetween) {
                    Text(formatCubaPhone(receiver), color = TextMain, fontSize = 16.sp, fontWeight = FontWeight.ExtraBold, letterSpacing = .5.sp)
                    val clipboard = LocalClipboardManager.current
                    IconButton(onClick = { clipboard.setText(AnnotatedString(receiver)); onMessage("Número de saldo copiado.") }) {
                        Icon(Icons.Outlined.ContentCopy, "Copiar número", tint = Cyan)
                    }
                }
                OutlinedButton(onClick = onSupport, modifier = Modifier.fillMaxWidth(), shape = RoundedCornerShape(13.dp)) {
                    Icon(Icons.Outlined.Chat, null); Spacer(Modifier.width(7.dp)); Text("Confirmar envío por WhatsApp")
                }
                Text("Envía el saldo al número indicado. Después registra el folio de la transferencia; el pago aparecerá como pendiente hasta que comprobemos la recepción.", color = TextMuted, fontSize = 10.sp, lineHeight = 15.sp)
                OutlinedTextField(value = payerPhone, onValueChange = { payerPhone = it.filter { c -> c.isDigit() || c == '+' }.take(18) }, modifier = Modifier.fillMaxWidth(), label = { Text("Tu número Cubacel (opcional)") }, leadingIcon = { Icon(Icons.Outlined.PhoneAndroid, null) }, singleLine = true, keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Phone), colors = fieldColors())
                OutlinedTextField(value = transferReference, onValueChange = { transferReference = it.take(160) }, modifier = Modifier.fillMaxWidth(), label = { Text("Código o detalle del SMS de confirmación") }, leadingIcon = { Icon(Icons.Outlined.Receipt, null) }, singleLine = true, colors = fieldColors())
            }
        }
        GradientActionButton(
            text = if (submitting) "Enviando solicitud…" else "Enviar solicitud de pago",
            icon = Icons.Outlined.ArrowForward,
            enabled = canContinue && !submitting,
            loading = submitting,
            onClick = {
                if (token.isNullOrBlank()) { onMessage("Inicia sesión desde Perfil para solicitar una recarga."); return@GradientActionButton }
                if (!canContinue) { onMessage("Primero verifica el ID del jugador."); return@GradientActionButton }
                if (transferReference.trim().length < 4) { onMessage("Introduce el folio de la transferencia de saldo."); return@GradientActionButton }
                scope.launch {
                    submitting = true
                    try {
                        ApiClient.createPaymentRequest(
                            token, product.productId,
                            playerId.takeIf { product.requiresPlayerId }, zoneId.ifBlank { null },
                            transferReference.trim(), payerPhone.ifBlank { null },
                            acceptUnverified
                        )
                        onPaymentCreated()
                    } catch (e: Exception) { onMessage(e.message ?: "No se pudo registrar el pago.") }
                    finally { submitting = false }
                }
            }
        )
        Text("Tu recarga se procesa después de confirmar el pago. Nunca compartas la contraseña de tu juego; solo solicitamos los datos necesarios para entregar el producto.", color = TextMuted, fontSize = 9.sp, lineHeight = 14.sp)
        Spacer(Modifier.height(12.dp))
    }
}

@Composable
private fun HelpScreen(onSupport: () -> Unit) {
    var expanded by remember { mutableIntStateOf(0) }
    val questions = listOf(
        "¿Cómo solicito una recarga?" to "Elige el juego y el producto, introduce el ID solicitado, revisa el precio final y sigue las instrucciones de pago.",
        "¿Cuándo se entrega mi compra?" to "Primero verificamos el pago. Después podrás seguir el estado desde Historial. El tiempo puede variar según el producto y la disponibilidad.",
        "¿Qué datos del juego debo compartir?" to "Solo los datos que la pantalla del producto solicite, como el ID de jugador o la zona. Nunca compartas tu contraseña.",
        "¿Qué significa «Pendiente»?" to "Hemos recibido tu solicitud, pero el pago todavía no está confirmado. Consulta Historial para revisar los cambios.",
        "¿Dónde encuentro mi código digital?" to "Cuando una Gift Card esté entregada, su código aparecerá en los detalles disponibles de tu historial.",
        "¿Qué hago si me equivoqué en el ID?" to "Contacta con soporte cuanto antes y comparte la referencia de tu pedido. No envíes otra transferencia hasta recibir ayuda.",
        "¿Cómo guardo mis productos favoritos?" to "Pulsa el corazón que aparece en una tarjeta de producto. Luego podrás encontrarlos en Favoritos desde el menú.",
        "¿Puedo repetir una compra anterior?" to "Abre Historial y pulsa Repetir compra. Recuperaremos el ID y la zona de tu pedido anterior para que los compruebes antes de solicitar otra recarga."
    )
    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(17.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
        SectionHeading("Centro de ayuda", "Respuestas claras para comprar con tranquilidad", Icons.Outlined.HelpOutline)
        Surface(color = Panel2, shape = RoundedCornerShape(17.dp)) {
            Row(Modifier.fillMaxWidth().padding(14.dp), horizontalArrangement = Arrangement.spacedBy(10.dp), verticalAlignment = Alignment.CenterVertically) {
                Icon(Icons.Outlined.Info, null, tint = Cyan, modifier = Modifier.size(23.dp))
                Text("Las solicitudes se procesan después de confirmar el pago. Revisa siempre el precio y los datos antes de continuar.", color = TextMuted, fontSize = 10.sp, lineHeight = 15.sp)
            }
        }
        Text("PREGUNTAS FRECUENTES", color = TextMuted, fontSize = 9.sp, fontWeight = FontWeight.Bold, letterSpacing = 1.sp)
        questions.forEachIndexed { index, pair ->
            Surface(color = Panel, shape = RoundedCornerShape(15.dp), border = BorderStroke(1.dp, BorderBlue),
                modifier = Modifier.fillMaxWidth().clickable { expanded = if (expanded == index) -1 else index }) {
                Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        Text(pair.first, color = TextMain, fontSize = 11.sp, fontWeight = FontWeight.SemiBold, modifier = Modifier.weight(1f))
                        Icon(if (expanded == index) Icons.Outlined.ExpandLess else Icons.Outlined.ExpandMore, contentDescription = null, tint = Cyan)
                    }
                    if (expanded == index) Text(pair.second, color = TextMuted, fontSize = 10.sp, lineHeight = 15.sp)
                }
            }
        }
        Surface(color = Panel, shape = RoundedCornerShape(18.dp), border = BorderStroke(1.dp, BorderBlue)) {
            Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    Icon(Icons.Outlined.SupportAgent, null, tint = Cyan)
                    Text("¿Necesitas ayuda personal?", color = TextMain, fontSize = 13.sp, fontWeight = FontWeight.Bold)
                }
                Text("Nuestro equipo puede ayudarte con una solicitud o un pago.", color = TextMuted, fontSize = 10.sp)
                GradientActionButton("Contactar soporte", Icons.Outlined.Chat, onClick = onSupport)
            }
        }
    }
}

@Composable
private fun OrdersScreen(
    token: String?,
    signedIn: Boolean,
    products: List<GameProduct>,
    onLogin: () -> Unit,
    onRepeat: (PaymentItem) -> Unit
) {
    var payments by remember { mutableStateOf<List<PaymentItem>>(emptyList()) }
    var error by remember { mutableStateOf<String?>(null) }
    var loading by remember { mutableStateOf(false) }
    var selectedHistory by remember { mutableIntStateOf(0) }
    LaunchedEffect(token, signedIn) {
        if (signedIn && !token.isNullOrBlank()) {
            loading = true
            try { payments = ApiClient.getPayments(token); error = null }
            catch (e: Exception) { error = e.message }
            finally { loading = false }
        }
    }
    Column(Modifier.fillMaxSize().padding(17.dp), verticalArrangement = Arrangement.spacedBy(14.dp)) {
        SectionHeading("Mi historial", "Controla tus pagos y las recargas", Icons.Outlined.ReceiptLong)
        if (!signedIn) {
            EmptyState("Inicia sesión", "Tu historial de pagos y entregas se guardará aquí.", Icons.Outlined.Lock, "Iniciar sesión", onLogin)
        } else {
            TabRow(selectedTabIndex = selectedHistory, containerColor = Color.Transparent, contentColor = Cyan) {
                Tab(selected = selectedHistory == 0, onClick = { selectedHistory = 0 }, text = { Text("Pagos") }, icon = { Icon(Icons.Outlined.AccountBalanceWallet, null) })
                Tab(selected = selectedHistory == 1, onClick = { selectedHistory = 1 }, text = { Text("Recargas") }, icon = { Icon(Icons.Outlined.Bolt, null) })
            }
            when {
                loading -> Box(Modifier.fillMaxWidth().padding(35.dp), contentAlignment = Alignment.Center) { CircularProgressIndicator(color = Cyan) }
                payments.isEmpty() -> EmptyState("Todavía no hay movimientos", error ?: "Tus pagos y pedidos aparecerán cuando realices una solicitud.", Icons.Outlined.Inventory2)
                else -> LazyColumn(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                    val shown = if (selectedHistory == 0) payments else payments.filter { it.deliveryStatus != "PENDING" }
                    items(shown, key = { it.id }) { payment ->
                        val canRepeat = products.any { it.productId == payment.productId && it.available }
                        PaymentHistoryCard(
                            payment = payment,
                            showPayment = selectedHistory == 0,
                            canRepeat = canRepeat,
                            onRepeat = { onRepeat(payment) }
                        )
                    }
                }
            }
            error?.let { Text(it, color = Color(0xFFFFA0A0), fontSize = 10.sp) }
        }
    }
}

@Composable
private fun PaymentHistoryCard(
    payment: PaymentItem,
    showPayment: Boolean,
    canRepeat: Boolean,
    onRepeat: () -> Unit
) {
    Surface(color = Panel, shape = RoundedCornerShape(17.dp), border = BorderStroke(1.dp, BorderBlue), modifier = Modifier.fillMaxWidth()) {
        Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                Box(Modifier.size(42.dp).clip(RoundedCornerShape(13.dp)).background(Panel2), contentAlignment = Alignment.Center) {
                    Icon(if (payment.productType == "GIFT_CARD") Icons.Outlined.CardGiftcard else Icons.Outlined.SportsEsports, null, tint = Cyan)
                }
                Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(2.dp)) {
                    Text(payment.productName, color = TextMain, fontWeight = FontWeight.Bold, fontSize = 12.sp, maxLines = 1, overflow = TextOverflow.Ellipsis)
                    Text(payment.gameName.ifBlank { "Producto digital" }, color = TextMuted, fontSize = 9.sp)
                }
                Text(formatPrice(payment.salePrice, payment.currency), color = Cyan, fontWeight = FontWeight.ExtraBold, fontSize = 12.sp)
            }
            HorizontalDivider(color = BorderBlue)
            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween, verticalAlignment = Alignment.CenterVertically) {
                Column(verticalArrangement = Arrangement.spacedBy(2.dp)) {
                    Text(if (showPayment) "ESTADO DEL PAGO" else "ESTADO DE RECARGA", color = TextMuted, fontSize = 8.sp, fontWeight = FontWeight.Bold)
                    Text(if (showPayment) "Saldo móvil" else "Ref. ${payment.id.take(8).uppercase(Locale.ROOT)}", color = TextMuted, fontSize = 9.sp)
                }
                StatusPill(if (showPayment) payment.paymentStatus else payment.deliveryStatus)
            }
            if (payment.playerId.isNotBlank()) Text("ID de jugador: ${payment.playerId}", color = TextMuted, fontSize = 9.sp)
            if (payment.transferReference.isNotBlank()) Text("Folio: ${payment.transferReference}", color = TextMuted, fontSize = 9.sp, maxLines = 1, overflow = TextOverflow.Ellipsis)
            payment.giftCardCodes.forEach { code ->
                Surface(color = Color(0xFF103E3B), shape = RoundedCornerShape(9.dp)) {
                    Row(Modifier.fillMaxWidth().padding(9.dp), verticalAlignment = Alignment.CenterVertically) {
                        Icon(Icons.Outlined.Key, null, tint = Green, modifier = Modifier.size(15.dp))
                        Spacer(Modifier.width(7.dp))
                        Text("Código: $code", color = TextMain, fontSize = 10.sp, fontWeight = FontWeight.Bold)
                    }
                }
            }
            Text(payment.createdAt.take(10).ifBlank { "Fecha pendiente" }, color = TextMuted, fontSize = 8.sp)
            OutlinedButton(
                onClick = onRepeat,
                enabled = canRepeat,
                modifier = Modifier.fillMaxWidth(),
                shape = RoundedCornerShape(12.dp),
                colors = ButtonDefaults.outlinedButtonColors(contentColor = Cyan, disabledContentColor = TextMuted)
            ) {
                Icon(Icons.Outlined.Replay, null, modifier = Modifier.size(17.dp))
                Spacer(Modifier.width(7.dp))
                Text(if (canRepeat) "Repetir compra" else "Producto no disponible")
            }
        }
    }
}

@Composable
private fun ReferralsScreen(token: String?, signedIn: Boolean, onLogin: () -> Unit, onMessage: (String) -> Unit) {
    var info by remember { mutableStateOf<ReferralInfo?>(null) }
    var error by remember { mutableStateOf<String?>(null) }
    val context = LocalContext.current
    val clipboard = LocalClipboardManager.current
    LaunchedEffect(token, signedIn) {
        if (signedIn && !token.isNullOrBlank()) try { info = ApiClient.getReferrals(token) } catch (e: Exception) { error = e.message }
    }
    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(17.dp), verticalArrangement = Arrangement.spacedBy(15.dp)) {
        SectionHeading("Invita y gana", "Comparte NextLevel con tus amigos", Icons.Outlined.Groups)
        if (!signedIn) {
            EmptyState("Crea tu cuenta", "Recibirás un código de invitación personal.", Icons.Outlined.CardGiftcard, "Iniciar sesión", onLogin)
        } else {
            Surface(color = Panel, shape = RoundedCornerShape(22.dp), border = BorderStroke(1.dp, BorderBlue), modifier = Modifier.fillMaxWidth()) {
                Column(Modifier.padding(19.dp), verticalArrangement = Arrangement.spacedBy(11.dp)) {
                    Text("TU CÓDIGO", color = Cyan, fontSize = 9.sp, fontWeight = FontWeight.Bold, letterSpacing = 1.7.sp)
                    Text(info?.code ?: "Cargando…", color = TextMain, fontSize = 28.sp, fontWeight = FontWeight.Black, letterSpacing = 2.sp)
                    Text("Comparte tu enlace. Cuando tus invitados realicen su primera compra completada, aparecerán como activos.", color = TextMuted, fontSize = 11.sp, lineHeight = 17.sp)
                    Button(onClick = {
                        val link = info?.link
                        if (!link.isNullOrBlank()) { clipboard.setText(AnnotatedString(link)); onMessage("Enlace copiado.") } else onMessage("No se pudo cargar tu enlace.")
                    }, modifier = Modifier.fillMaxWidth(), colors = ButtonDefaults.buttonColors(containerColor = Blue)) {
                        Icon(Icons.Outlined.ContentCopy, null); Spacer(Modifier.width(7.dp)); Text("Copiar enlace")
                    }
                    OutlinedButton(onClick = {
                        info?.link?.let { link ->
                            val share = Intent(Intent.ACTION_SEND).setType("text/plain").putExtra(Intent.EXTRA_TEXT, "Únete a NextLevel: $link")
                            context.startActivity(Intent.createChooser(share, "Compartir invitación"))
                        }
                    }, modifier = Modifier.fillMaxWidth()) { Icon(Icons.Outlined.Share, null); Spacer(Modifier.width(7.dp)); Text("Compartir invitación") }
                }
            }
            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                MiniStat(info?.total?.toString() ?: "—", "Invitados", Icons.Outlined.Group, Modifier.weight(1f))
                MiniStat(info?.active?.toString() ?: "—", "Activos", Icons.Outlined.Verified, Modifier.weight(1f))
            }
            Surface(color = Panel2, shape = RoundedCornerShape(15.dp)) {
                Row(Modifier.padding(13.dp), horizontalArrangement = Arrangement.spacedBy(9.dp), verticalAlignment = Alignment.CenterVertically) {
                    Icon(Icons.Outlined.Info, null, tint = Cyan)
                    Text("Comparte tu código de invitación. Cuando haya beneficios disponibles, encontrarás aquí sus condiciones.", color = TextMuted, fontSize = 10.sp, lineHeight = 15.sp)
                }
            }
            error?.let { Text(it, color = Color(0xFFFFA0A0), fontSize = 10.sp) }
        }
    }
}

@Composable
private fun ProfileScreen(session: SessionStore, signedIn: Boolean, onSignedIn: () -> Unit, onLogout: () -> Unit) {
    var registering by remember { mutableStateOf(false) }
    var email by remember { mutableStateOf("") }
    var password by remember { mutableStateOf("") }
    var referralCode by remember { mutableStateOf("") }
    var busy by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf<String?>(null) }
    val scope = rememberCoroutineScope()
    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(17.dp), verticalArrangement = Arrangement.spacedBy(15.dp)) {
        SectionHeading("Mi perfil", "Tu cuenta NextLevel", Icons.Outlined.AccountCircle)
        if (signedIn) {
            Surface(color = Panel, shape = RoundedCornerShape(22.dp), border = BorderStroke(1.dp, BorderBlue), modifier = Modifier.fillMaxWidth()) {
                Column(Modifier.fillMaxWidth().padding(21.dp), horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.spacedBy(10.dp)) {
                    Box(Modifier.size(75.dp).clip(CircleShape).background(Brush.linearGradient(listOf(BlueLight, Color(0xFF123B75)))), contentAlignment = Alignment.Center) { Icon(Icons.Outlined.Person, null, tint = Color.White, modifier = Modifier.size(37.dp)) }
                    Text("Cuenta conectada", color = TextMain, fontWeight = FontWeight.ExtraBold, fontSize = 18.sp)
                    Text("Tu perfil, historial y referencias están sincronizados.", color = TextMuted, fontSize = 11.sp)
                    OutlinedButton(onClick = onLogout, modifier = Modifier.fillMaxWidth()) { Icon(Icons.Outlined.Logout, null); Spacer(Modifier.width(7.dp)); Text("Cerrar sesión") }
                }
            }
        } else {
            Surface(color = Panel, shape = RoundedCornerShape(22.dp), border = BorderStroke(1.dp, BorderBlue), modifier = Modifier.fillMaxWidth()) {
                Column(Modifier.padding(18.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
                    Box(Modifier.fillMaxWidth(), contentAlignment = Alignment.Center) { BrandMark(58) }
                    Text(if (registering) "Crea tu cuenta" else "Bienvenido a NextLevel", color = TextMain, fontWeight = FontWeight.ExtraBold, fontSize = 20.sp)
                    Text(if (registering) "Guarda tus pedidos y recibe tu código de invitación." else "Inicia sesión para comprar y consultar tus pagos.", color = TextMuted, fontSize = 11.sp, lineHeight = 16.sp)
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp), modifier = Modifier.fillMaxWidth()) {
                        FilterChip(selected = !registering, onClick = { registering = false; error = null }, label = { Text("Entrar") }, leadingIcon = { Icon(Icons.Outlined.Login, null, modifier = Modifier.size(15.dp)) })
                        FilterChip(selected = registering, onClick = { registering = true; error = null }, label = { Text("Registrarme") }, leadingIcon = { Icon(Icons.Outlined.PersonAdd, null, modifier = Modifier.size(15.dp)) })
                    }
                    OutlinedTextField(value = email, onValueChange = { email = it }, modifier = Modifier.fillMaxWidth(), label = { Text("Correo electrónico") }, leadingIcon = { Icon(Icons.Outlined.Email, null) }, keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Email), singleLine = true, colors = fieldColors())
                    OutlinedTextField(value = password, onValueChange = { password = it }, modifier = Modifier.fillMaxWidth(), label = { Text("Contraseña") }, leadingIcon = { Icon(Icons.Outlined.Lock, null) }, visualTransformation = PasswordVisualTransformation(), singleLine = true, colors = fieldColors())
                    if (registering) OutlinedTextField(value = referralCode, onValueChange = { referralCode = it.uppercase(Locale.ROOT) }, modifier = Modifier.fillMaxWidth(), label = { Text("Código de referencia (opcional)") }, leadingIcon = { Icon(Icons.Outlined.CardGiftcard, null) }, singleLine = true, colors = fieldColors())
                    error?.let { Text(it, color = Color(0xFFFF9B9B), fontSize = 10.sp) }
                    GradientActionButton(
                        text = if (busy) "Un momento…" else if (registering) "Crear cuenta" else "Iniciar sesión",
                        icon = if (registering) Icons.Outlined.PersonAdd else Icons.Outlined.Login,
                        enabled = !busy,
                        loading = busy,
                        onClick = {
                            if (email.isBlank() || password.length < 8) { error = "Escribe un correo y una contraseña de al menos 8 caracteres."; return@GradientActionButton }
                            scope.launch {
                                busy = true; error = null
                                try {
                                    val result = if (registering) ApiClient.register(email.trim(), password, referralCode.ifBlank { null }) else ApiClient.login(email.trim(), password)
                                    val token = result.optString("token")
                                    if (token.isBlank()) error = "El servidor no devolvió una sesión válida."
                                    else { session.saveToken(token); onSignedIn() }
                                } catch (e: Exception) { error = e.message ?: "No se pudo completar el acceso." }
                                finally { busy = false }
                            }
                        }
                    )
                }
            }
        }
        Surface(color = Panel2, shape = RoundedCornerShape(15.dp), modifier = Modifier.fillMaxWidth()) {
            Row(Modifier.padding(13.dp), horizontalArrangement = Arrangement.spacedBy(9.dp), verticalAlignment = Alignment.CenterVertically) {
                Icon(Icons.Outlined.Shield, null, tint = Cyan)
                Column {
                    Text("Tu cuenta está protegida", color = TextMain, fontWeight = FontWeight.SemiBold, fontSize = 11.sp)
                    Text("Nunca compartas tu contraseña de Free Fire. Solo necesitamos tu ID de jugador.", color = TextMuted, fontSize = 9.sp, lineHeight = 13.sp)
                }
            }
        }
    }
}

@Composable
private fun GradientActionButton(
    text: String,
    icon: androidx.compose.ui.graphics.vector.ImageVector,
    enabled: Boolean = true,
    loading: Boolean = false,
    onClick: () -> Unit
) {
    val interaction = remember { MutableInteractionSource() }
    val pressed by interaction.collectIsPressedAsState()
    val scaleValue by animateFloatAsState(
        targetValue = if (pressed && enabled) 0.985f else 1f,
        animationSpec = tween(120, easing = FastOutSlowInEasing),
        label = "gradient-button-press"
    )
    Row(
        modifier = Modifier.fillMaxWidth().height(54.dp).scale(scaleValue)
            .shadow(if (enabled) 8.dp else 0.dp, RoundedCornerShape(17.dp), ambientColor = Color(0x443B8FFF), spotColor = Color(0x443B8FFF))
            .clip(RoundedCornerShape(17.dp))
            .background(
                if (enabled) Brush.horizontalGradient(listOf(Color(0xFF277EFA), Color(0xFF1763C7), Color(0xFF174B9D)))
                else Brush.horizontalGradient(listOf(Color(0xFF344B68), Color(0xFF263A53)))
            )
            .border(1.dp, if (enabled) Color(0x664EA8FF) else BorderBlue, RoundedCornerShape(17.dp))
            .clickable(interactionSource = interaction, indication = null, enabled = enabled, onClick = onClick)
            .padding(horizontal = 18.dp),
        horizontalArrangement = Arrangement.Center,
        verticalAlignment = Alignment.CenterVertically
    ) {
        if (loading) CircularProgressIndicator(Modifier.size(19.dp), color = Color.White, strokeWidth = 2.dp)
        else Icon(icon, contentDescription = null, tint = Color.White, modifier = Modifier.size(19.dp))
        Spacer(Modifier.width(9.dp))
        Text(text, color = Color.White, fontWeight = FontWeight.Bold, fontSize = 13.sp, letterSpacing = .1.sp)
    }
}

@Composable
private fun SectionHeading(title: String, subtitle: String, icon: androidx.compose.ui.graphics.vector.ImageVector) {
    Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(10.dp)) {
        Box(Modifier.size(42.dp).clip(RoundedCornerShape(14.dp)).background(Color(0xFF12395F)), contentAlignment = Alignment.Center) { Icon(icon, null, tint = Cyan) }
        Column(verticalArrangement = Arrangement.spacedBy(2.dp)) {
            Text(title, color = TextMain, fontSize = 19.sp, fontWeight = FontWeight.ExtraBold)
            Text(subtitle, color = TextMuted, fontSize = 10.sp)
        }
    }
}

@Composable
private fun MiniStat(value: String, label: String, icon: androidx.compose.ui.graphics.vector.ImageVector, modifier: Modifier = Modifier) {
    Surface(color = Panel, shape = RoundedCornerShape(15.dp), border = BorderStroke(1.dp, BorderBlue), modifier = modifier) {
        Column(Modifier.padding(horizontal = 12.dp, vertical = 10.dp), verticalArrangement = Arrangement.spacedBy(3.dp)) {
            Icon(icon, null, tint = Cyan, modifier = Modifier.size(17.dp))
            Text(value, color = TextMain, fontWeight = FontWeight.ExtraBold, fontSize = 17.sp)
            Text(label, color = TextMuted, fontSize = 8.sp)
        }
    }
}

@Composable
private fun EmptyState(title: String, body: String, icon: androidx.compose.ui.graphics.vector.ImageVector, action: String? = null, onAction: (() -> Unit)? = null) {
    Surface(color = Panel, shape = RoundedCornerShape(20.dp), border = BorderStroke(1.dp, BorderBlue), modifier = Modifier.fillMaxWidth()) {
        Column(Modifier.padding(22.dp), horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.spacedBy(9.dp)) {
            Icon(icon, null, tint = Cyan, modifier = Modifier.size(32.dp))
            Text(title, color = TextMain, fontWeight = FontWeight.Bold, fontSize = 13.sp)
            Text(body, color = TextMuted, fontSize = 10.sp, lineHeight = 15.sp)
            if (action != null && onAction != null) OutlinedButton(onClick = onAction) { Text(action) }
        }
    }
}

@Composable
private fun StatusPill(status: String) {
    val normalized = status.uppercase(Locale.ROOT)
    val (label, color) = when (normalized) {
        "COMPLETED" -> "Completado" to Green
        "REFUNDED" -> "Reembolsado" to Color(0xFFFFA46C)
        "REJECTED" -> "Rechazado" to Color(0xFFFF8888)
        "FAILED", "PROVIDER_ERROR", "NEEDS_SUPPORT" -> "Contacta soporte" to Color(0xFFFF8888)
        "APPROVED" -> "Aprobado" to Green
        "PROCESSING" -> "Procesando" to Cyan
        "PENDING_REVIEW", "PENDING" -> "Pendiente" to Color(0xFFFFC46B)
        "NOT_CREATED" -> "Sin enviar" to TextMuted
        "SALDO" -> "SALDO" to Cyan
        else -> status.take(15) to Cyan
    }
    Surface(color = color.copy(alpha = .13f), shape = CircleShape) {
        Text(label, color = color, fontSize = 8.sp, fontWeight = FontWeight.Bold, modifier = Modifier.padding(horizontal = 8.dp, vertical = 5.dp))
    }
}

@Composable
private fun BrandMark(size: Int) {
    Box(Modifier.size(size.dp).clip(RoundedCornerShape((size / 3).dp)).background(Brush.linearGradient(listOf(Cyan, Blue, Color(0xFF17468B)))), contentAlignment = Alignment.Center) {
        Text("N", color = Color.White, fontWeight = FontWeight.Black, fontSize = (size * .55f).sp, letterSpacing = (-2).sp)
    }
}

private fun productIcon(product: GameProduct): androidx.compose.ui.graphics.vector.ImageVector {
    val key = (product.gameId + product.gameName).lowercase(Locale.ROOT)
    return when {
        product.type == "GIFT_CARD" -> Icons.Outlined.CardGiftcard
        "free" in key -> Icons.Outlined.LocalFireDepartment
        "pubg" in key -> Icons.Outlined.SportsEsports
        "genshin" in key -> Icons.Outlined.AutoAwesome
        "mobile-legends" in key || "legends" in key -> Icons.Outlined.Shield
        "blood" in key || "arena" in key -> Icons.Outlined.Bolt
        else -> Icons.Outlined.VideogameAsset
    }
}

@Composable
private fun fieldColors() = OutlinedTextFieldDefaults.colors(
    focusedBorderColor = Cyan, unfocusedBorderColor = Color(0xFF31516F),
    focusedLabelColor = Cyan, unfocusedLabelColor = TextMuted,
    cursorColor = Cyan, focusedTextColor = TextMain, unfocusedTextColor = TextMain,
    focusedLeadingIconColor = Cyan, unfocusedLeadingIconColor = TextMuted
)

private fun formatCubaPhone(number: String): String {
    val digits = number.filter(Char::isDigit)
    return if (digits.length == 10 && digits.startsWith("53")) "+53 ${digits.substring(2, 5)}${digits.substring(5)}" else number
}

private fun formatPrice(amount: Double, currency: String): String {
    val formatted = String.format(Locale.US, "%.2f", amount)
    return when (currency.uppercase(Locale.ROOT)) {
        "USD", "NXC" -> "US$ $formatted"
        else -> "$formatted ${currency.uppercase(Locale.ROOT)}"
    }
}

private fun openSupport(context: android.content.Context, onMessage: (String) -> Unit) {
    val number = BuildConfig.WHATSAPP_NUMBER.filter(Char::isDigit)
    if (number.isBlank()) { onMessage("El WhatsApp de soporte aún no está configurado."); return }
    val uri = Uri.parse("https://wa.me/$number?text=Hola%2C%20necesito%20ayuda%20con%20NextLevel")
    try { context.startActivity(Intent(Intent.ACTION_VIEW, uri)) }
    catch (_: Exception) { onMessage("No se pudo abrir WhatsApp.") }
}
