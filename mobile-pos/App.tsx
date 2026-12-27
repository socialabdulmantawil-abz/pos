import { StatusBar } from "expo-status-bar";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  ActivityIndicator,
  Keyboard,
  Modal,
  Pressable,
  SafeAreaView,
  ScrollView,
  StyleSheet,
  Text,
  TextInput,
  type StyleProp,
  type TextInputInstance,
  type TextStyle,
  type ViewStyle,
  View,
  useWindowDimensions,
} from "react-native";
import {
  apiUrl,
  changePin,
  completeSale,
  currentUser,
  listBranches,
  loadCategories,
  loadCheckoutCatalog,
  loadProducts,
  lookupBarcode,
  quoteCart,
  signIn,
  signOut,
  type Branch,
  type CatalogProduct,
  type Category,
  type PaymentMethod,
  type ProductRow,
  type Quote,
} from "./src/api";

type User = { full_name: string; employee_number: string; role: string; must_change_pin: boolean };
type ProductChoice = ProductRow & {
  productUnitId: string;
  unitName: string;
};
type CartLine = ProductChoice & {
  quantityMilli: number;
  stepMilli: number;
};

const GREEN = "#1f5c46";
const GREEN_TINT = "#e0f1e8";
const BACKGROUND = "#f2f5f3";
const TEXT = "#18231e";
const MUTED = "#68746e";
const BORDER = "#d4dfd9";

function quantityText(quantityMilli: number) {
  const whole = Math.floor(quantityMilli / 1000);
  const fraction = quantityMilli % 1000;
  if (fraction === 0) return String(whole);
  return `${whole}.${String(fraction).padStart(3, "0").replace(/0+$/, "")}`;
}

function formatMoney(value: string | undefined) {
  if (!value) return "\u20b10.00";
  const [whole, fraction = "00"] = value.split(".");
  const grouped = whole.replace(/\B(?=(\d{3})+(?!\d))/g, ",");
  return `\u20b1${grouped}.${fraction.padEnd(2, "0").slice(0, 2)}`;
}

function editDistance(left: string, right: string) {
  const previous = Array.from({ length: right.length + 1 }, (_, index) => index);
  for (let row = 1; row <= left.length; row += 1) {
    let diagonal = previous[0];
    previous[0] = row;
    for (let column = 1; column <= right.length; column += 1) {
      const above = previous[column];
      previous[column] = Math.min(
        previous[column] + 1,
        previous[column - 1] + 1,
        diagonal + (left[row - 1] === right[column - 1] ? 0 : 1),
      );
      diagonal = above;
    }
  }
  return previous[right.length];
}

function scoreProduct(product: ProductChoice, query: string) {
  const needle = query.trim().toLocaleLowerCase();
  if (!needle) return 0;
  const fields = [product.name, product.name_fil, product.sku, product.barcode]
    .map((field) => field.toLocaleLowerCase())
    .filter(Boolean);
  const direct = fields.find((field) => field.includes(needle));
  if (direct) return direct.startsWith(needle) ? 0 : 0.08;
  return Math.min(...fields.map((field) => {
    const candidates = [field, ...field.split(/\s+/)];
    return Math.min(...candidates.map((candidate) =>
      editDistance(needle, candidate) / Math.max(needle.length, candidate.length, 1),
    ));
  }));
}

function makeProductChoices(products: ProductRow[], catalogProducts: CatalogProduct[]) {
  const units = new Map(catalogProducts.map((product) => [product.id, product]));
  return products.filter((product) => product.is_active).flatMap((product) => {
    const catalogProduct = units.get(product.id);
    const unit = catalogProduct?.units.find((candidate) => candidate.is_base)
      ?? catalogProduct?.units[0];
    if (!unit) return [];
    return [{ ...product, productUnitId: unit.id, unitName: unit.name }];
  });
}

function ScreenButton({
  children,
  onPress,
  style,
  textStyle,
  disabled,
}: {
  children: string;
  onPress: () => void;
  style?: StyleProp<ViewStyle>;
  textStyle?: StyleProp<TextStyle>;
  disabled?: boolean;
}) {
  return (
    <Pressable
      accessibilityRole="button"
      disabled={disabled}
      onPress={onPress}
      style={({ pressed }) => [
        styles.button,
        style,
        pressed && !disabled ? styles.pressed : null,
        disabled ? styles.disabledButton : null,
      ]}
    >
      <Text style={[styles.buttonText, textStyle]}>{children}</Text>
    </Pressable>
  );
}

export default function App() {
  const { height } = useWindowDimensions();
  const searchRef = useRef<TextInputInstance>(null);
  const quoteSequence = useRef(0);
  const [user, setUser] = useState<User | null>(null);
  const [employeeNumber, setEmployeeNumber] = useState("");
  const [pin, setPin] = useState("");
  const [newPin, setNewPin] = useState("");
  const [requiresPinChange, setRequiresPinChange] = useState(false);
  const [loginBusy, setLoginBusy] = useState(false);
  const [checkingSession, setCheckingSession] = useState(true);
  const [branches, setBranches] = useState<Branch[]>([]);
  const [branchId, setBranchId] = useState("");
  const [categories, setCategories] = useState<Category[]>([]);
  const [products, setProducts] = useState<ProductChoice[]>([]);
  const [search, setSearch] = useState("");
  const [cart, setCart] = useState<CartLine[]>([]);
  const [quote, setQuote] = useState<Quote | null>(null);
  const [quoteBusy, setQuoteBusy] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [highlightId, setHighlightId] = useState("");
  const [categoryId, setCategoryId] = useState("");
  const [actionsOpen, setActionsOpen] = useState(false);
  const [paymentMethod, setPaymentMethod] = useState<PaymentMethod | null>(null);
  const [paymentAmount, setPaymentAmount] = useState("");
  const [paymentReference, setPaymentReference] = useState("");
  const [paymentBusy, setPaymentBusy] = useState(false);

  const activeBranch = branches.find((branch) => branch.id === branchId);
  const searchResults = useMemo(() => {
    if (!search.trim()) return [];
    return products
      .map((product) => ({ product, score: scoreProduct(product, search) }))
      .filter(({ score }) => score <= 0.5)
      .sort((left, right) => left.score - right.score || left.product.name.localeCompare(right.product.name))
      .slice(0, 2)
      .map(({ product }) => product);
  }, [products, search]);
  const categoryProducts = useMemo(
    () => products.filter((product) => product.category_id === categoryId),
    [products, categoryId],
  );
  const quoteLines = quote?.lines ?? [];
  const lineByUnitId = new Map(quoteLines.map((line) => [line.product_unit_id, line]));

  const refreshQuote = useCallback(async (nextCart: CartLine[], nextBranchId = branchId) => {
    const sequence = quoteSequence.current + 1;
    quoteSequence.current = sequence;
    if (!nextCart.length || !nextBranchId) {
      setQuote(null);
      setQuoteBusy(false);
      return;
    }
    setQuoteBusy(true);
    setError("");
    try {
      const response = await quoteCart(nextBranchId, nextCart.map((line) => ({
        product_unit_id: line.productUnitId,
        quantity: quantityText(line.quantityMilli),
      })));
      if (sequence === quoteSequence.current) setQuote(response);
    } catch (reason) {
      if (sequence === quoteSequence.current) {
        setQuote(null);
        setError(reason instanceof Error ? reason.message : "Could not quote the cart.");
      }
    } finally {
      if (sequence === quoteSequence.current) setQuoteBusy(false);
    }
  }, [branchId]);

  const loadBranchData = useCallback(async (nextBranchId: string) => {
    const [productRows, categoryRows, checkoutCatalog] = await Promise.all([
      loadProducts(),
      loadCategories(),
      loadCheckoutCatalog(nextBranchId),
    ]);
    setProducts(makeProductChoices(productRows, checkoutCatalog.catalog.products));
    setCategories(categoryRows);
    setBranchId(nextBranchId);
    setCart([]);
    setQuote(null);
    setError("");
  }, []);

  const loadBranchChoices = useCallback(async () => {
    const available = (await listBranches()).filter((branch) => branch.is_active);
    if (!available.length) throw new Error("No active branch is assigned to this employee.");
    setBranches(available);
    const initial = available.find((branch) => branch.is_main) ?? available[0];
    await loadBranchData(initial.id);
  }, [loadBranchData]);

  useEffect(() => {
    let mounted = true;
    currentUser()
      .then(async (sessionUser) => {
        if (!mounted) return;
        if (!["owner", "manager", "cashier"].includes(sessionUser.role)) {
          setError("This employee does not have POS access.");
          return;
        }
        setUser(sessionUser);
        if (sessionUser.must_change_pin) setRequiresPinChange(true);
        else await loadBranchChoices();
      })
      .catch(() => {
        if (mounted) setUser(null);
      })
      .finally(() => {
        if (mounted) setCheckingSession(false);
      });
    return () => { mounted = false; };
  }, [loadBranchChoices]);

  const addChoice = useCallback((product: ProductChoice, unitId = product.productUnitId, unitName = product.unitName) => {
    const stepMilli = product.sold_by_weight && unitName.toLocaleLowerCase() === "kg" ? 250 : 1000;
    const existing = cart.find((line) => line.productUnitId === unitId);
    const nextLine: CartLine = existing
      ? { ...existing, quantityMilli: existing.quantityMilli + stepMilli }
      : { ...product, productUnitId: unitId, unitName, quantityMilli: stepMilli, stepMilli };
    const nextCart = [nextLine, ...cart.filter((line) => line.productUnitId !== unitId)];
    setCart(nextCart);
    setHighlightId(unitId);
    setNotice("");
    void refreshQuote(nextCart);
  }, [cart, refreshQuote]);

  const adjustQuantity = (unitId: string) => {
    const nextCart = cart.map((line) => line.productUnitId === unitId
      ? { ...line, quantityMilli: line.quantityMilli + line.stepMilli }
      : line);
    setCart(nextCart);
    setNotice("");
    void refreshQuote(nextCart);
  };

  const handleSearchSubmit = async () => {
    const value = search.trim();
    if (!value || busy) return;
    Keyboard.dismiss();
    setBusy(true);
    setError("");
    try {
      try {
        const match = await lookupBarcode(value);
        const product = products.find((candidate) => candidate.id === match.product_id);
        if (!product) throw new Error("This barcode is not in the active product catalog.");
        addChoice(product, match.unit_id, match.unit_name);
        setSearch("");
        return;
      } catch (reason) {
        if (reason instanceof Error && reason.message !== "Request failed (404).") throw reason;
      }
      const first = searchResults[0];
      if (!first) {
        setError("No matching product found.");
        return;
      }
      addChoice(first);
      setSearch("");
    } finally {
      setBusy(false);
    }
  };

  const handleSignIn = async () => {
    if (!employeeNumber.trim() || !pin.trim()) {
      setError("Enter your employee number and PIN.");
      return;
    }
    setLoginBusy(true);
    setError("");
    try {
      const signedIn = await signIn(employeeNumber.trim(), pin.trim());
      if (!["owner", "manager", "cashier"].includes(signedIn.role)) {
        await signOut();
        throw new Error("This employee does not have POS access.");
      }
      setUser(signedIn);
      if (signedIn.must_change_pin) {
        setRequiresPinChange(true);
      } else {
        setPin("");
        await loadBranchChoices();
      }
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Sign in failed.");
      setUser(null);
    } finally {
      setLoginBusy(false);
      setCheckingSession(false);
    }
  };

  const handlePinChange = async () => {
    if (!pin || newPin.length < 6) {
      setError("Enter your current PIN and a new PIN with at least six digits.");
      return;
    }
    setLoginBusy(true);
    setError("");
    try {
      await changePin(pin, newPin);
      setRequiresPinChange(false);
      setPin("");
      setNewPin("");
      await loadBranchChoices();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not change the PIN.");
    } finally {
      setLoginBusy(false);
    }
  };

  const openPayment = (method: PaymentMethod) => {
    if (!quote || quoteBusy || cart.length === 0) return;
    setPaymentMethod(method);
    setPaymentAmount(quote.total);
    setPaymentReference("");
    setError("");
  };

  const handlePayment = async () => {
    if (!paymentMethod || !quote || !branchId) return;
    if (!/^\d+(\.\d{1,2})?$/.test(paymentAmount.trim())) {
      setError("Enter a valid amount with up to two decimal places.");
      return;
    }
    if (["gcash", "maya"].includes(paymentMethod) && !paymentReference.trim()) {
      setError("Enter the e-wallet transaction reference.");
      return;
    }
    setPaymentBusy(true);
    setError("");
    try {
      const result = await completeSale(
        branchId,
        cart.map((line) => ({ product_unit_id: line.productUnitId, quantity: quantityText(line.quantityMilli) })),
        paymentMethod,
        paymentAmount.trim(),
        paymentReference.trim(),
      );
      setCart([]);
      setQuote(null);
      setPaymentMethod(null);
      setNotice(result.change_due !== "0.00"
        ? `Sale saved. Change due ${formatMoney(result.change_due)}.`
        : `Sale saved. Receipt ${result.receipt_number}.`);
      setSearch("");
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not save the sale.");
    } finally {
      setPaymentBusy(false);
    }
  };

  if (checkingSession) {
    return <SafeAreaView style={styles.centered}><ActivityIndicator color={GREEN} size="large" /></SafeAreaView>;
  }

  if (user && requiresPinChange) {
    return (
      <SafeAreaView style={styles.loginScreen}>
        <StatusBar style="dark" />
        <View style={styles.loginCard}>
          <Text style={styles.brandEyebrow}>PIN UPDATE REQUIRED</Text>
          <Text style={styles.loginTitle}>Set a new PIN</Text>
          <Text style={styles.loginCopy}>Your current PIN must be changed before checkout.</Text>
          <TextInput accessibilityLabel="Current PIN" keyboardType="number-pad" onChangeText={setPin} placeholder="Current PIN" secureTextEntry style={styles.loginInput} value={pin} />
          <TextInput accessibilityLabel="New PIN" keyboardType="number-pad" onChangeText={setNewPin} placeholder="New PIN" secureTextEntry style={styles.loginInput} value={newPin} />
          {error ? <Text accessibilityRole="alert" style={styles.errorText}>{error}</Text> : null}
          <ScreenButton disabled={loginBusy} onPress={() => void handlePinChange()} style={styles.loginButton}>{loginBusy ? "Saving…" : "Save new PIN"}</ScreenButton>
        </View>
      </SafeAreaView>
    );
  }

  if (!user) {
    return (
      <SafeAreaView style={styles.loginScreen}>
        <StatusBar style="dark" />
        <View style={styles.loginCard}>
          <Text style={styles.brandEyebrow}>GROCERY REGISTER</Text>
          <Text style={styles.loginTitle}>Cashier sign in</Text>
          <Text style={styles.loginCopy}>Use the employee number and PIN issued by HR.</Text>
          <TextInput
            accessibilityLabel="Employee number"
            autoCapitalize="characters"
            onChangeText={setEmployeeNumber}
            onSubmitEditing={() => undefined}
            placeholder="Employee number"
            returnKeyType="next"
            style={styles.loginInput}
            value={employeeNumber}
          />
          <TextInput
            accessibilityLabel="PIN"
            keyboardType="number-pad"
            onChangeText={setPin}
            onSubmitEditing={() => void handleSignIn()}
            placeholder="PIN"
            secureTextEntry
            style={styles.loginInput}
            value={pin}
          />
          {error ? <Text accessibilityRole="alert" style={styles.errorText}>{error}</Text> : null}
          <ScreenButton disabled={loginBusy} onPress={() => void handleSignIn()} style={styles.loginButton}>
            {loginBusy ? "Signing in…" : "Sign in"}
          </ScreenButton>
          <Text style={styles.apiAddress}>Server: {apiUrl()}</Text>
        </View>
      </SafeAreaView>
    );
  }

  const selectedCategory = categories.find((category) => category.id === categoryId);
  const paymentLabel = paymentMethod === "gcash" ? "GCash"
    : paymentMethod === "maya" ? "Maya"
      : paymentMethod === "card" ? "Card" : "Cash";

  return (
    <SafeAreaView style={styles.screen}>
      <StatusBar style="dark" />
      <View style={styles.topBar}>
        <View style={styles.topBrand}>
          <Text style={styles.brandEyebrow}>POS REGISTER</Text>
          <Text style={styles.topTitle}>Checkout</Text>
        </View>
        <View style={styles.topControls}>
          <Text style={styles.operatorName}>{user.full_name}</Text>
          <View style={styles.branchChoices}>
            {branches.map((branch) => (
              <Pressable
                accessibilityRole="button"
                key={branch.id}
                onPress={() => {
                  if (branch.id !== branchId) void loadBranchData(branch.id).catch((reason) => setError(reason.message));
                }}
                style={[styles.branchChip, branch.id === branchId ? styles.branchChipActive : null]}
              >
                <Text style={[styles.branchChipText, branch.id === branchId ? styles.branchChipTextActive : null]}>{branch.name}</Text>
              </Pressable>
            ))}
          </View>
          <Pressable accessibilityRole="button" onPress={() => { void signOut().finally(() => setUser(null)); }} style={styles.signOutButton}>
            <Text style={styles.signOutText}>Sign out</Text>
          </Pressable>
        </View>
      </View>

      <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={styles.categoryRail}>
        {categories.map((category) => (
          <Pressable
            accessibilityRole="button"
            key={category.id}
            onPress={() => setCategoryId(category.id)}
            style={({ pressed }) => [styles.categoryButton, pressed ? styles.pressed : null]}
          >
            <Text style={styles.categoryButtonText}>{category.name}</Text>
          </Pressable>
        ))}
      </ScrollView>

      <View style={styles.searchBlock}>
        <Text style={styles.searchLabel}>Scan barcode or search item</Text>
        <TextInput
          accessibilityLabel="Barcode or item name"
          autoCapitalize="none"
          autoCorrect={false}
          blurOnSubmit={false}
          onChangeText={setSearch}
          onSubmitEditing={() => void handleSearchSubmit()}
          placeholder="Barcode or item name"
          ref={searchRef}
          returnKeyType="go"
          style={styles.searchInput}
          value={search}
        />
        {search.length > 0 ? (
          <View style={styles.searchResults}>
            {searchResults.length ? searchResults.map((product) => (
              <Pressable
                accessibilityRole="button"
                key={product.id}
                onPress={() => { addChoice(product); setSearch(""); Keyboard.dismiss(); }}
                style={styles.searchResultRow}
              >
                <View style={styles.searchResultName}>
                  <Text style={styles.searchResultTitle} numberOfLines={1}>{product.name}</Text>
                  <Text style={styles.searchResultMeta}>{product.sku} · {product.category}</Text>
                </View>
                <Text style={styles.searchResultAdd}>Add</Text>
              </Pressable>
            )) : <Text style={styles.emptySearch}>No close matches</Text>}
          </View>
        ) : null}
      </View>

      <View style={styles.tableCard}>
        <View style={styles.tableHeader}>
          <Text style={[styles.headerCell, styles.itemColumn]}>Item</Text>
          <Text style={[styles.headerCell, styles.quantityColumn]}>Qty</Text>
          <Text style={[styles.headerCell, styles.priceColumn]}>Price</Text>
          <Text style={[styles.headerCell, styles.amountColumn]}>Amount</Text>
        </View>
        <ScrollView style={styles.cartScroll} contentContainerStyle={cart.length ? null : styles.emptyCartContent}>
          {cart.length ? cart.map((line) => {
            const quoted = lineByUnitId.get(line.productUnitId);
            const highlighted = line.productUnitId === highlightId;
            return (
              <View key={line.productUnitId} style={[styles.cartRow, highlighted ? styles.cartRowHighlight : null]}>
                <View style={styles.itemColumn}>
                  <Text numberOfLines={2} style={styles.itemName}>{line.name}</Text>
                  {line.sold_by_weight ? <Text style={styles.itemUnit}>{line.unitName} · sold by weight</Text> : null}
                </View>
                <View style={[styles.quantityColumn, styles.quantityCell]}>
                  <Text style={styles.quantityValue}>{quantityText(line.quantityMilli)}</Text>
                  <ScreenButton onPress={() => adjustQuantity(line.productUnitId)} style={styles.plusButton} textStyle={styles.plusText}>+</ScreenButton>
                </View>
                <Text style={[styles.priceValue, styles.priceColumn]}>{quoted ? formatMoney(quoted.unit_price) : "—"}{line.sold_by_weight ? " / kg" : ""}</Text>
                <Text style={[styles.amountValue, styles.amountColumn]}>{quoted ? formatMoney(quoted.line_total) : "—"}</Text>
              </View>
            );
          }) : (
            <View style={styles.emptyState}>
              <Text style={styles.emptyTitle}>Ready to scan</Text>
              <Text style={styles.emptyCopy}>Scan a barcode or search for a product to begin.</Text>
            </View>
          )}
        </ScrollView>
      </View>

      {error ? <Text accessibilityRole="alert" style={styles.inlineError}>{error}</Text> : null}
      {notice ? <Text accessibilityRole="status" style={styles.noticeText}>{notice}</Text> : null}

      <View style={styles.checkoutRow}>
        <View style={styles.totalBlock}>
          <Text style={styles.totalValue}>{formatMoney(quote?.total)}</Text>
          <Text style={styles.totalCaption}>
            Total · {quote?.lines.length ?? 0} {quote?.lines.length === 1 ? "line" : "lines"}
            {quoteBusy ? " · Updating" : ""}
          </Text>
        </View>
        <View style={styles.payChoices}>
          {([
            ["cash", "Cash", "▣"],
            ["gcash", "GCash", "▤"],
            ["maya", "Maya", "▦"],
            ["card", "Card", "▰"],
          ] as [PaymentMethod, string, string][]).map(([method, label, glyph]) => (
            <Pressable
              accessibilityRole="button"
              disabled={!quote || quoteBusy || !cart.length}
              key={method}
              onPress={() => openPayment(method)}
              style={({ pressed }) => [styles.payButton, pressed ? styles.pressed : null, (!quote || quoteBusy || !cart.length) ? styles.disabledButton : null]}
            >
              <Text style={styles.payGlyph}>{glyph}</Text>
              <Text style={styles.payLabel}>{label}</Text>
            </Pressable>
          ))}
        </View>
      </View>

      <Pressable
        accessibilityRole="button"
        accessibilityState={{ expanded: actionsOpen }}
        onPress={() => setActionsOpen((open) => !open)}
        style={styles.actionsBar}
      >
        <Text style={styles.actionsBarText}>{actionsOpen ? "⌄  Actions" : "⌃  Actions"}</Text>
      </Pressable>
      {actionsOpen ? (
        <View style={styles.actionsPanel}>
          <View style={styles.actionInfo}>
            <Text style={styles.actionInfoTitle}>Register actions</Text>
            <Text style={styles.actionInfoCopy}>This tablet is online. Product prices and sale totals are checked by the server.</Text>
          </View>
          <ScreenButton onPress={() => { void loadBranchData(branchId).catch((reason) => setError(reason.message)); }} style={styles.refreshButton} textStyle={styles.refreshButtonText}>
            Refresh catalog
          </ScreenButton>
        </View>
      ) : null}

      <Modal animationType="slide" onRequestClose={() => setCategoryId("")} transparent visible={Boolean(categoryId)}>
        <View style={styles.sheetBackdrop}>
          <Pressable accessibilityLabel="Close category sheet" onPress={() => setCategoryId("")} style={styles.sheetDismissArea} />
          <View style={[styles.categorySheet, { height: Math.max(320, height * 0.5) }]}>
            <View style={styles.sheetHeader}>
              <View>
                <Text style={styles.sheetEyebrow}>CATEGORY</Text>
                <Text style={styles.sheetTitle}>{selectedCategory?.name}</Text>
              </View>
              <ScreenButton onPress={() => setCategoryId("")} style={styles.doneButton} textStyle={styles.doneButtonText}>Done</ScreenButton>
            </View>
            <ScrollView contentContainerStyle={styles.productGrid}>
              {categoryProducts.map((product) => (
                <Pressable
                  accessibilityRole="button"
                  key={product.id}
                  onPress={() => addChoice(product)}
                  style={({ pressed }) => [styles.productTile, pressed ? styles.pressed : null]}
                >
                  <Text numberOfLines={2} style={styles.productTileName}>{product.name}</Text>
                  <Text style={styles.productTileMeta}>{product.sku} · {product.base_unit}</Text>
                </Pressable>
              ))}
            </ScrollView>
          </View>
        </View>
      </Modal>

      <Modal animationType="slide" onRequestClose={() => setPaymentMethod(null)} transparent visible={Boolean(paymentMethod)}>
        <View style={styles.paymentBackdrop}>
          <Pressable accessibilityLabel="Close payment" onPress={() => setPaymentMethod(null)} style={styles.paymentDismissArea} />
          <View style={styles.paymentSheet}>
            <Text style={styles.sheetEyebrow}>COMPLETE SALE</Text>
            <Text style={styles.sheetTitle}>{paymentLabel}</Text>
            <View style={styles.paymentTotalRow}>
              <Text style={styles.paymentTotalLabel}>Sale total</Text>
              <Text style={styles.paymentTotalValue}>{formatMoney(quote?.total)}</Text>
            </View>
            <Text style={styles.fieldLabel}>{paymentMethod === "cash" ? "Amount received" : "Amount paid"}</Text>
            <TextInput
              accessibilityLabel={paymentMethod === "cash" ? "Amount received" : "Amount paid"}
              keyboardType="decimal-pad"
              onChangeText={setPaymentAmount}
              selectTextOnFocus
              style={styles.paymentInput}
              value={paymentAmount}
            />
            {paymentMethod === "gcash" || paymentMethod === "maya" ? (
              <>
                <Text style={styles.fieldLabel}>Transaction reference</Text>
                <TextInput
                  accessibilityLabel="Transaction reference"
                  autoCapitalize="characters"
                  onChangeText={setPaymentReference}
                  style={styles.paymentInput}
                  value={paymentReference}
                />
              </>
            ) : null}
            {error ? <Text accessibilityRole="alert" style={styles.errorText}>{error}</Text> : null}
            <View style={styles.paymentActions}>
              <ScreenButton onPress={() => setPaymentMethod(null)} style={styles.cancelPayButton} textStyle={styles.cancelPayText}>Back</ScreenButton>
              <ScreenButton disabled={paymentBusy} onPress={() => void handlePayment()} style={styles.confirmPayButton}>
                {paymentBusy ? "Saving…" : "Confirm payment"}
              </ScreenButton>
            </View>
          </View>
        </View>
      </Modal>
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: BACKGROUND, paddingHorizontal: 18, paddingTop: 8, paddingBottom: 12 },
  centered: { flex: 1, alignItems: "center", justifyContent: "center", backgroundColor: BACKGROUND },
  topBar: { minHeight: 50, flexDirection: "row", alignItems: "center", justifyContent: "space-between", marginBottom: 9 },
  topBrand: { gap: 1 },
  brandEyebrow: { color: GREEN, fontSize: 11, fontWeight: "800", letterSpacing: 1.5 },
  topTitle: { color: TEXT, fontSize: 23, fontWeight: "800" },
  topControls: { flexDirection: "row", alignItems: "center", gap: 10 },
  operatorName: { color: MUTED, fontSize: 13, fontWeight: "600", maxWidth: 150 },
  branchChoices: { flexDirection: "row", gap: 6 },
  branchChip: { minHeight: 42, minWidth: 70, justifyContent: "center", alignItems: "center", paddingHorizontal: 12, borderRadius: 12, borderWidth: 1, borderColor: BORDER, backgroundColor: "#fff" },
  branchChipActive: { backgroundColor: GREEN, borderColor: GREEN },
  branchChipText: { color: TEXT, fontSize: 13, fontWeight: "700" },
  branchChipTextActive: { color: "#fff" },
  signOutButton: { minHeight: 44, justifyContent: "center", paddingHorizontal: 12 },
  signOutText: { color: GREEN, fontSize: 13, fontWeight: "700" },
  categoryRail: { gap: 10, paddingVertical: 3, marginBottom: 8 },
  categoryButton: { minWidth: 144, minHeight: 60, paddingHorizontal: 20, borderWidth: 1.5, borderColor: GREEN, borderRadius: 14, alignItems: "center", justifyContent: "center", backgroundColor: "#fff" },
  categoryButtonText: { color: GREEN, fontSize: 19, fontWeight: "800" },
  searchBlock: { zIndex: 2, marginBottom: 9 },
  searchLabel: { color: MUTED, fontSize: 14, marginBottom: 5 },
  searchInput: { height: 60, borderWidth: 2, borderColor: GREEN, borderRadius: 16, paddingHorizontal: 18, backgroundColor: "#fff", color: TEXT, fontSize: 20 },
  searchResults: { position: "absolute", top: 87, left: 0, right: 0, backgroundColor: "#fff", borderWidth: 1, borderColor: BORDER, borderRadius: 14, overflow: "hidden", elevation: 6 },
  searchResultRow: { minHeight: 64, paddingHorizontal: 16, paddingVertical: 9, flexDirection: "row", alignItems: "center", borderBottomWidth: 1, borderBottomColor: BORDER },
  searchResultName: { flex: 1, paddingRight: 12 },
  searchResultTitle: { color: TEXT, fontSize: 17, fontWeight: "700" },
  searchResultMeta: { color: MUTED, fontSize: 12, marginTop: 3 },
  searchResultAdd: { color: GREEN, fontSize: 14, fontWeight: "800" },
  emptySearch: { color: MUTED, padding: 16, fontSize: 14 },
  tableCard: { flex: 1, minHeight: 130, borderWidth: 1, borderColor: BORDER, borderRadius: 16, backgroundColor: "#fff", overflow: "hidden" },
  tableHeader: { flexDirection: "row", alignItems: "center", minHeight: 42, marginHorizontal: 14, paddingHorizontal: 6, borderBottomWidth: 1, borderBottomColor: BORDER },
  headerCell: { color: MUTED, fontSize: 13, fontWeight: "700" },
  itemColumn: { flex: 4 },
  quantityColumn: { flex: 2, alignItems: "center" },
  priceColumn: { flex: 2, textAlign: "right" },
  amountColumn: { flex: 2, textAlign: "right" },
  cartScroll: { flex: 1 },
  cartRow: { minHeight: 64, marginHorizontal: 14, paddingHorizontal: 6, flexDirection: "row", alignItems: "center", borderBottomWidth: 1, borderBottomColor: "#e6ece8" },
  cartRowHighlight: { backgroundColor: GREEN_TINT },
  itemName: { color: TEXT, fontSize: 17, fontWeight: "700" },
  itemUnit: { color: MUTED, fontSize: 11, marginTop: 2 },
  quantityCell: { flexDirection: "row", justifyContent: "center", alignItems: "center", gap: 10 },
  quantityValue: { minWidth: 34, textAlign: "center", color: TEXT, fontSize: 17, fontWeight: "700" },
  button: { minHeight: 48, minWidth: 48, borderRadius: 12, paddingHorizontal: 16, justifyContent: "center", alignItems: "center" },
  plusButton: { width: 44, height: 44, minWidth: 44, minHeight: 44, paddingHorizontal: 0, backgroundColor: "#fff", borderWidth: 1, borderColor: "#c6d2cb", borderRadius: 12 },
  plusText: { color: TEXT, fontSize: 22, fontWeight: "500" },
  buttonText: { color: "#fff", fontSize: 15, fontWeight: "800" },
  pressed: { opacity: 0.78 },
  disabledButton: { opacity: 0.45 },
  priceValue: { color: TEXT, fontSize: 14, fontWeight: "600" },
  amountValue: { color: TEXT, fontSize: 16, fontWeight: "800" },
  emptyCartContent: { flexGrow: 1 },
  emptyState: { flex: 1, justifyContent: "center", alignItems: "center", padding: 20 },
  emptyTitle: { color: TEXT, fontSize: 18, fontWeight: "800" },
  emptyCopy: { color: MUTED, fontSize: 13, marginTop: 5, textAlign: "center" },
  inlineError: { color: "#a12b20", fontSize: 13, marginTop: 6, marginBottom: 2 },
  noticeText: { color: GREEN, fontSize: 13, fontWeight: "700", marginTop: 6, marginBottom: 2 },
  checkoutRow: { minHeight: 94, flexDirection: "row", alignItems: "center", justifyContent: "space-between", gap: 14, paddingTop: 8 },
  totalBlock: { minWidth: 210 },
  totalValue: { color: TEXT, fontSize: 32, fontWeight: "900" },
  totalCaption: { color: MUTED, fontSize: 13, marginTop: 1 },
  payChoices: { flex: 1, flexDirection: "row", justifyContent: "flex-end", gap: 8 },
  payButton: { minHeight: 78, minWidth: 104, maxWidth: 170, flex: 1, paddingVertical: 9, borderRadius: 14, backgroundColor: GREEN, justifyContent: "center", alignItems: "center", gap: 3 },
  payGlyph: { color: "#fff", fontSize: 22, fontWeight: "700" },
  payLabel: { color: "#fff", fontSize: 17, fontWeight: "800" },
  actionsBar: { height: 54, borderWidth: 1.5, borderColor: GREEN, borderRadius: 13, alignItems: "center", justifyContent: "center", backgroundColor: "#fff" },
  actionsBarText: { color: GREEN, fontSize: 17, fontWeight: "800" },
  actionsPanel: { minHeight: 80, paddingHorizontal: 14, paddingVertical: 10, flexDirection: "row", alignItems: "center", justifyContent: "space-between", gap: 12, borderWidth: 1, borderColor: BORDER, borderRadius: 12, marginTop: 6, backgroundColor: "#fff" },
  actionInfo: { flex: 1 },
  actionInfoTitle: { color: TEXT, fontSize: 14, fontWeight: "800" },
  actionInfoCopy: { color: MUTED, fontSize: 12, marginTop: 2 },
  refreshButton: { backgroundColor: GREEN, minHeight: 48 },
  refreshButtonText: { fontSize: 13 },
  sheetBackdrop: { flex: 1, backgroundColor: "rgba(16,31,24,0.34)", justifyContent: "flex-end" },
  sheetDismissArea: { flex: 1 },
  categorySheet: { backgroundColor: BACKGROUND, borderTopLeftRadius: 20, borderTopRightRadius: 20, paddingTop: 16, paddingHorizontal: 18, paddingBottom: 12 },
  sheetHeader: { minHeight: 62, flexDirection: "row", justifyContent: "space-between", alignItems: "center", marginBottom: 8 },
  sheetEyebrow: { color: GREEN, fontSize: 11, letterSpacing: 1.3, fontWeight: "800" },
  sheetTitle: { color: TEXT, fontSize: 22, fontWeight: "900", marginTop: 2 },
  doneButton: { minHeight: 48, backgroundColor: GREEN },
  doneButtonText: { fontSize: 14 },
  productGrid: { flexDirection: "row", flexWrap: "wrap", gap: 10, paddingBottom: 10 },
  productTile: { width: "31.5%", minHeight: 74, padding: 12, backgroundColor: "#fff", borderRadius: 13, borderWidth: 1, borderColor: BORDER, justifyContent: "center" },
  productTileName: { color: TEXT, fontSize: 15, fontWeight: "700" },
  productTileMeta: { color: MUTED, fontSize: 11, marginTop: 5 },
  paymentBackdrop: { flex: 1, backgroundColor: "rgba(16,31,24,0.42)", justifyContent: "flex-end" },
  paymentDismissArea: { flex: 1 },
  paymentSheet: { width: "100%", maxWidth: 640, alignSelf: "center", backgroundColor: "#fff", borderTopLeftRadius: 20, borderTopRightRadius: 20, padding: 22 },
  paymentTotalRow: { flexDirection: "row", justifyContent: "space-between", alignItems: "center", paddingVertical: 12, marginTop: 10, borderTopWidth: 1, borderBottomWidth: 1, borderColor: BORDER },
  paymentTotalLabel: { color: MUTED, fontSize: 15 },
  paymentTotalValue: { color: TEXT, fontSize: 24, fontWeight: "900" },
  fieldLabel: { color: TEXT, fontSize: 13, fontWeight: "700", marginTop: 12, marginBottom: 5 },
  paymentInput: { height: 50, paddingHorizontal: 12, borderWidth: 1, borderColor: BORDER, borderRadius: 11, color: TEXT, fontSize: 17 },
  paymentActions: { flexDirection: "row", justifyContent: "flex-end", gap: 10, marginTop: 18 },
  cancelPayButton: { backgroundColor: "#eef2ef" },
  cancelPayText: { color: TEXT },
  confirmPayButton: { minWidth: 170, backgroundColor: GREEN },
  loginScreen: { flex: 1, backgroundColor: BACKGROUND, justifyContent: "center", alignItems: "center", padding: 24 },
  loginCard: { width: "100%", maxWidth: 480, padding: 26, borderRadius: 20, backgroundColor: "#fff", borderWidth: 1, borderColor: BORDER },
  loginTitle: { color: TEXT, fontSize: 28, fontWeight: "900", marginTop: 6 },
  loginCopy: { color: MUTED, fontSize: 14, marginTop: 5, marginBottom: 18 },
  loginInput: { height: 54, paddingHorizontal: 14, marginBottom: 10, borderRadius: 12, borderColor: BORDER, borderWidth: 1, color: TEXT, fontSize: 17 },
  loginButton: { minHeight: 54, marginTop: 4, backgroundColor: GREEN },
  apiAddress: { color: MUTED, fontSize: 10, textAlign: "center", marginTop: 12 },
  errorText: { color: "#a12b20", fontSize: 13, marginTop: 6 },
});
