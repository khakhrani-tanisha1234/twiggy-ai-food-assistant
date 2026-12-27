import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import {
  ArrowDown, ArrowLeft, ArrowUpRight, BadgeCheck, Check, ChevronDown, CircleHelp,
  Clock3, Leaf, LoaderCircle, LogOut, MessageSquarePlus, Minus, Plus, Search,
  Send, Settings2, ShieldCheck, ShoppingBag, Sparkles, UtensilsCrossed, X,
} from "lucide-react";
import { ApiError, apiRequest, authApi, commerceApi } from "./api.js";

const TOKEN_KEY = "twiggy.session.token";
const SESSION_KEY = "twiggy.chat.session";
const INITIAL_MESSAGE = {
  id: "welcome",
  role: "assistant",
  content: "Hi, I’m Genie. Tell me what you’re craving and I’ll help you find something that fits your preferences.",
  suggestions: [
    "Find vegetarian restaurants in Mumbai",
    "Show menu R001",
    "Show my cart",
    "Preview my order",
  ],
};

const toolDescriptions = {
  search_restaurants: "Searching restaurants",
  get_menu: "Checking a restaurant menu",
  add_to_cart: "Updating your cart",
  view_cart: "Retrieving your cart",
  preview_order: "Preparing your order preview",
  place_order: "Placing your order",
  track_order: "Checking order status",
  cancel_order: "Requesting order cancellation",
};

const toolLabels = {
  search_restaurants: "Search restaurants",
  get_menu: "Get menu",
  add_to_cart: "Add to cart",
  view_cart: "View cart",
  preview_order: "Preview order",
  place_order: "Place order",
  track_order: "Track order",
  cancel_order: "Cancel order",
};

const toolStatusLabels = {
  waiting_approval: "Waiting for approval",
  running: "Running",
  completed: "Completed",
  failed: "Failed",
  blocked: "Blocked",
};

function makeSessionId() {
  return globalThis.crypto?.randomUUID?.() || `session-${Date.now()}-${Math.random().toString(16).slice(2)}`;
}

function getErrorMessage(error) {
  if (error instanceof ApiError) {
    if (error.status === 401) return "Your session expired. Please sign in again.";
    return typeof error.message === "string" ? error.message : "The request could not be completed.";
  }
  return error?.message || "Something went wrong. Please try again.";
}

function money(value) {
  return `₹${Number(value || 0).toLocaleString("en-IN")}`;
}

function MessageText({ message }) {
  const className = `message-bubble ${message.failed ? "message-failed" : ""}`;
  if (message.role !== "assistant") {
    return <div className={className}>{message.content}</div>;
  }
  return (
    <div className={className}>
      <ReactMarkdown
        remarkPlugins={[remarkGfm]}
        components={{
          a: ({ href, children }) => (
            <a href={href} target="_blank" rel="noopener noreferrer">{children}</a>
          ),
          img: () => null,
        }}
      >
        {message.content}
      </ReactMarkdown>
    </div>
  );
}

function AuthScreen({ onAuthenticated }) {
  const [mode, setMode] = useState("login");
  const [form, setForm] = useState({
    email: "", password: "", diet: "veg", allergens: "", city: "", address: "", budget: "500",
  });
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  function change(event) {
    setForm((current) => ({ ...current, [event.target.name]: event.target.value }));
  }

  async function submit(event) {
    event.preventDefault();
    setError("");
    setBusy(true);
    try {
      if (mode === "signup") {
        await authApi.signup({
          email: form.email,
          password: form.password,
          diet: form.diet,
          allergens: form.allergens.split(",").map((item) => item.trim()).filter(Boolean),
          city: form.city,
          address: form.address || null,
          budget: Number(form.budget),
        });
      }
      const result = await authApi.login(form.email, form.password);
      onAuthenticated(result.access_token);
    } catch (requestError) {
      setError(getErrorMessage(requestError));
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="auth-page">
      <div className="auth-brand"><span className="brand-mark"><Leaf size={21} /></span><span>Twiggy</span></div>
      <section className="auth-card">
        <div className="auth-emblem"><Sparkles size={21} /></div>
        <p className="eyebrow">YOUR PERSONAL FOOD ASSISTANT</p>
        <h1>{mode === "login" ? "Welcome back" : "Let’s get to know you"}</h1>
        <p className="muted">{mode === "login" ? "Sign in to pick up where you left off." : "Create your account and set your food preferences."}</p>
        <form className="auth-form" onSubmit={submit}>
          <label>Email address<input name="email" type="email" autoComplete="email" required value={form.email} onChange={change} placeholder="you@example.com" /></label>
          <label>Password<input name="password" type="password" autoComplete={mode === "login" ? "current-password" : "new-password"} minLength={8} required value={form.password} onChange={change} placeholder="At least 8 characters" /></label>
          {mode === "signup" && (
            <>
              <label>City<input name="city" required minLength={2} value={form.city} onChange={change} placeholder="Bengaluru" /></label>
              <label>Delivery address<input name="address" value={form.address} onChange={change} placeholder="Street, area, city" /></label>
              <div className="form-row">
                <label>Food preference<select name="diet" value={form.diet} onChange={change}><option value="veg">Vegetarian</option><option value="nonveg">Non-vegetarian</option><option value="jain">Jain</option><option value="eggetarian">Eggetarian</option></select></label>
                <label>Budget (₹)<input name="budget" type="number" min="1" value={form.budget} onChange={change} /></label>
              </div>
              <label>Allergens <span className="optional">(comma separated)</span><input name="allergens" value={form.allergens} onChange={change} placeholder="peanut, dairy" /></label>
            </>
          )}
          {error && <div className="inline-error" role="alert">{error}</div>}
          <button className="primary-button auth-submit" disabled={busy}>
            {busy ? <LoaderCircle className="spin" size={18} /> : null}
            {mode === "login" ? "Sign in" : "Create account"}
          </button>
        </form>
        <p className="auth-switch">
          {mode === "login" ? "New to Twiggy?" : "Already have an account?"}
          <button type="button" onClick={() => { setError(""); setMode(mode === "login" ? "signup" : "login"); }}>
            {mode === "login" ? "Create an account" : "Sign in"}
          </button>
        </p>
        <div className="auth-security"><ShieldCheck size={15} /> Your account and food preferences stay private.</div>
      </section>
      <div className="auth-bottom">Good food, thoughtfully found.</div>
    </main>
  );
}

function ProfileEditor({ profile, onClose, onSave }) {
  const [form, setForm] = useState({
    diet: profile.diet,
    city: profile.city,
    address: profile.address || "",
    budget: profile.budget,
    allergens: (profile.allergens || []).join(", "),
  });
  const [error, setError] = useState("");
  const [saving, setSaving] = useState(false);

  async function submit(event) {
    event.preventDefault();
    setSaving(true);
    setError("");
    try {
      const updated = await onSave({
        diet: form.diet,
        city: form.city,
        address: form.address || null,
        budget: Number(form.budget),
        allergens: form.allergens.split(",").map((item) => item.trim()).filter(Boolean),
      });
      onClose();
      return updated;
    } catch (saveError) {
      setError(getErrorMessage(saveError));
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="modal-backdrop" onMouseDown={(event) => event.target === event.currentTarget && onClose()}>
      <section className="modal-card" role="dialog" aria-modal="true" aria-labelledby="profile-title">
        <div className="modal-heading"><div><p className="eyebrow">YOUR DETAILS</p><h2 id="profile-title">Food preferences</h2></div><button className="icon-button" onClick={onClose} aria-label="Close"><X size={19} /></button></div>
        <form className="profile-form" onSubmit={submit}>
          <label>Email<input value={profile.email} disabled /></label>
          <label>Dietary preference<select value={form.diet} onChange={(e) => setForm({ ...form, diet: e.target.value })}><option value="veg">Vegetarian</option><option value="nonveg">Non-vegetarian</option><option value="jain">Jain</option><option value="eggetarian">Eggetarian</option></select></label>
          <label>City<input required minLength={2} value={form.city} onChange={(e) => setForm({ ...form, city: e.target.value })} /></label>
          <label>Delivery address<textarea rows="2" value={form.address} onChange={(e) => setForm({ ...form, address: e.target.value })} /></label>
          <label>Allergens <span className="optional">(comma separated)</span><input value={form.allergens} onChange={(e) => setForm({ ...form, allergens: e.target.value })} /></label>
          <label>Default food budget (₹)<input type="number" min="1" required value={form.budget} onChange={(e) => setForm({ ...form, budget: e.target.value })} /></label>
          {error && <div className="inline-error">{error}</div>}
          <div className="modal-actions"><button type="button" className="secondary-button" onClick={onClose}>Cancel</button><button className="primary-button" disabled={saving}>{saving ? "Saving…" : "Save preferences"}</button></div>
        </form>
      </section>
    </div>
  );
}

function RestaurantList({ restaurants, onShowMenu }) {
  return (
    <div className="restaurant-grid">
      {restaurants.map((restaurant) => (
        <article className="restaurant-card" key={restaurant.id}>
          <div className="restaurant-art"><UtensilsCrossed size={23} /><span>{restaurant.cuisine}</span></div>
          <div className="restaurant-content">
            <div className="restaurant-title-row"><h3>{restaurant.name}</h3><span className="rating">★ {restaurant.rating?.toFixed?.(1) ?? restaurant.rating}</span></div>
            <p>{restaurant.cuisine} · {restaurant.city} · {"₹".repeat(Math.max(1, restaurant.price_band || 1))}</p>
            <div className="restaurant-footer"><span className={restaurant.is_open ? "open-label" : "closed-label"}>{restaurant.is_open ? "Open now" : "Currently closed"}</span><button className="text-button" onClick={() => onShowMenu(restaurant.id)}>View menu <ArrowUpRight size={14} /></button></div>
          </div>
        </article>
      ))}
    </div>
  );
}

function MenuList({ dishes, onAdd, disabled }) {
  return (
    <div className="menu-list">
      {dishes.map((dish) => (
        <article className="dish-card" key={dish.id}>
          <div className="dish-icon"><UtensilsCrossed size={19} /></div>
          <div className="dish-info">
            <div className="dish-heading"><h3>{dish.name}</h3><span className={`diet-tag ${dish.veg_type === "veg" ? "veg" : "nonveg"}`}>{dish.veg_type}</span></div>
            <p>{dish.jain_friendly ? "Jain friendly · " : ""}Spice {dish.spice_level}/5 · {dish.prep_minutes} min</p>
            <p className="allergen-line">Allergens: {Array.isArray(dish.allergens) && dish.allergens.length ? dish.allergens.join(", ") : "Not listed"}</p>
          </div>
          <div className="dish-action"><strong>{money(dish.price)}</strong><button className="add-button" onClick={() => onAdd(dish.id)} disabled={disabled} aria-label={`Add ${dish.name}`}><Plus size={17} /> Add</button></div>
        </article>
      ))}
    </div>
  );
}

function OrderPreviewCard({ preview, onConfirm, confirming, confirmAgain }) {
  return (
    <section className="preview-card">
      <div className="preview-heading"><div className="preview-icon"><ShoppingBag size={19} /></div><div><h3>Order preview</h3><p>Review everything before placing your order.</p></div></div>
      <div className="preview-restaurant"><span>Restaurant</span><strong>{preview.restaurant_name}</strong></div>
      <div className="preview-items">
        {(preview.items || []).map((item) => <div className="preview-item" key={item.dish_id}><span>{item.quantity} × {item.dish_name}</span><strong>{money(item.line_total)}</strong></div>)}
      </div>
      <div className="preview-address"><span>Delivering to</span><strong>{preview.delivery_address}</strong></div>
      <div className="preview-total"><span>Total</span><strong>{money(preview.total)}</strong></div>
      {preview.expires_at && <p className="expiry-note"><Clock3 size={13} /> Confirmation expires {new Date(preview.expires_at).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" })}</p>}
      {preview.requires_additional_confirmation && <div className="high-value-note"><CircleHelp size={15} /> Orders above ₹2,000 need a second confirmation.</div>}
      <button className="primary-button confirm-order" onClick={onConfirm} disabled={confirming}>
        {confirming ? <LoaderCircle className="spin" size={16} /> : <Check size={16} />}
        {confirmAgain ? "Confirm again & place order" : preview.requires_additional_confirmation ? "Continue to extra confirmation" : "Confirm & place order"}
      </button>
      <p className="confirmation-footnote">No order is placed until you select the confirmation button.</p>
    </section>
  );
}

function MessageData({ data, onShowMenu, onAdd, onConfirm, confirming, confirmAgain, busy }) {
  if (!data) return null;
  if (Array.isArray(data.restaurants) && data.restaurants.length) {
    return <RestaurantList restaurants={data.restaurants} onShowMenu={onShowMenu} />;
  }
  if (Array.isArray(data.menu) && data.menu.length) return <MenuList dishes={data.menu} onAdd={onAdd} disabled={busy} />;
  if (data.preview) return <OrderPreviewCard preview={data.preview} onConfirm={onConfirm} confirming={confirming} confirmAgain={confirmAgain} />;
  if (data.order) {
    const order = data.order;
    return <div className="order-result"><BadgeCheck size={19} /><div><strong>{order.status || "Order updated"}</strong><span>Order ID: {order.order_id || order.id || "See order details"}</span>{order.restaurant_name && <span>{order.restaurant_name}</span>}{order.items?.map((item) => <span key={item.dish_id}>{item.quantity} × {item.dish_name} · {money(item.line_total)}</span>)}{order.total != null && <span>Total: {money(order.total)}</span>}{order.delivery_address && <span>Delivering to: {order.delivery_address}</span>}</div></div>;
  }
  if (data.cart) return <div className="data-note"><ShoppingBag size={16} /> Cart response received. Your cart panel has been refreshed.</div>;
  if (data.success === false) return <div className="inline-error">{typeof data.error === "string" ? data.error : data.error?.detail || "The action could not be completed."}</div>;
  return null;
}

function ToolActivity({ events }) {
  return (
    <section className="side-section tool-section">
      <div className="section-title"><div><span className="section-icon purple"><Sparkles size={15} /></span><h2>Genie activity</h2></div><span className="live-dot">Live</span></div>
      {!events.length ? (
        <div className="empty-activity"><div className="activity-empty-icon"><Sparkles size={18} /></div><strong>Nothing happening yet</strong><span>Genie’s real tool activity will appear here as you chat.</span></div>
      ) : (
        <div className="tool-events">
          {events.slice(0, 8).map((event) => (
            <article className="tool-event" key={event.id}>
              <span className={`event-status ${event.status}`} />
              <div className="event-main">
                <div className="event-name-row">
                  <strong>{toolLabels[event.name] || event.name}</strong>
                  {Number.isFinite(event.duration_ms) && <span>{event.duration_ms} ms</span>}
                </div>
                <p>{event.description || toolDescriptions[event.name] || "Processing your request."}</p>
                <div className="event-summary">{event.summary}</div>
                <div className="event-meta">
                  {toolStatusLabels[event.status] || "Status unavailable"}
                  {event.status === "blocked" ? " · Not sent to MCP" : ""}
                </div>
              </div>
            </article>
          ))}
        </div>
      )}
      <p className="side-footnote">Shows real backend activity and result summaries. Private request details are hidden.</p>
    </section>
  );
}

function CartPanel({ cart, loading, error, onRefresh, onQuantity, onRemove, onPreview, busyItem, busy }) {
  const cartIsEmpty = !cart || !cart.items?.length;
  return (
    <section className="side-section cart-section">
      <div className="section-title"><div><span className="section-icon green"><ShoppingBag size={15} /></span><h2>Your cart</h2></div><button className="refresh-button" onClick={onRefresh} disabled={loading || busy || Boolean(busyItem)} aria-label="Refresh cart"><ArrowDown size={15} /></button></div>
      {loading ? <div className="cart-loading"><LoaderCircle className="spin" size={18} /> Loading cart…</div> : null}
      {error && <div className="cart-error">{error}</div>}
      {!loading && cartIsEmpty && !error && <div className="empty-cart"><ShoppingBag size={21} /><strong>Your cart is empty</strong><span>Browse a menu and add a dish to get started.</span></div>}
      {!loading && cart && !cartIsEmpty && (
        <>
          <div className="cart-restaurant">{cart.restaurant_name}</div>
          <div className="cart-items">
            {cart.items?.map((item) => (
              <article className="cart-item" key={item.id}>
                <div className="cart-item-top"><div><strong>{item.dish_name}</strong><span>{money(item.unit_price)} each</span></div><button className="remove-button" onClick={() => onRemove(item.id)} disabled={busy || busyItem === item.id} aria-label={`Remove ${item.dish_name}`}><X size={15} /></button></div>
                <div className="cart-item-bottom"><div className="quantity-control"><button onClick={() => onQuantity(item, item.quantity - 1)} disabled={busy || busyItem === item.id || item.quantity <= 1} aria-label="Decrease quantity"><Minus size={13} /></button><span>{item.quantity}</span><button onClick={() => onQuantity(item, item.quantity + 1)} disabled={busy || busyItem === item.id || item.quantity >= 20} aria-label="Increase quantity"><Plus size={13} /></button></div><strong>{money(item.line_total)}</strong></div>
              </article>
            ))}
          </div>
          <div className="cart-total"><span>Subtotal <small>({cart.total_items} items)</small></span><strong>{money(cart.subtotal)}</strong></div>
          <button className="primary-button preview-button" onClick={onPreview} disabled={busy || Boolean(busyItem)}>Preview order <ArrowUpRight size={16} /></button>
        </>
      )}
    </section>
  );
}

function Dashboard({ token, profile, onProfile, onLogout }) {
  const [sessionId, setSessionId] = useState(() => sessionStorage.getItem(SESSION_KEY) || makeSessionId());
  const [messages, setMessages] = useState([INITIAL_MESSAGE]);
  const [draft, setDraft] = useState("");
  const [busy, setBusy] = useState(false);
  const [loadingLabel, setLoadingLabel] = useState("");
  const [cart, setCart] = useState(null);
  const [cartLoading, setCartLoading] = useState(false);
  const [cartError, setCartError] = useState("");
  const [toolEvents, setToolEvents] = useState([]);
  const [preview, setPreview] = useState(null);
  const [confirming, setConfirming] = useState(false);
  const [confirmAgain, setConfirmAgain] = useState(false);
  const [busyItem, setBusyItem] = useState("");
  const [showProfile, setShowProfile] = useState(false);
  const [mobilePanel, setMobilePanel] = useState("chat");
  const [searchOpen, setSearchOpen] = useState(false);
  const [searchForm, setSearchForm] = useState({ city: profile.city || "", cuisine: "", min_rating: "", is_open: "true", vegetarian: "", max_price_band: "" });
  const [searching, setSearching] = useState(false);
  const [searchResults, setSearchResults] = useState(null);
  const [searchError, setSearchError] = useState("");
  const [notice, setNotice] = useState("");
  const [showJumpToLatest, setShowJumpToLatest] = useState(false);
  const conversationRef = useRef(null);
  const isNearBottomRef = useRef(true);
  const scrollIntentRef = useRef("");
  const previousMessageCountRef = useRef(messages.length);
  const requestLockRef = useRef(false);
  const cartMutationLockRef = useRef(false);
  const cartFetchSequenceRef = useRef(0);
  const inputRef = useRef(null);

  function invalidatePreviewMessages(reason) {
    setMessages((current) => current.map((message) => message.data?.preview
      ? { ...message, content: reason, data: null }
      : message));
  }

  useEffect(() => {
    sessionStorage.setItem(SESSION_KEY, sessionId);
  }, [sessionId]);

  function scrollToLatest(behavior = "smooth") {
    const conversation = conversationRef.current;
    if (!conversation) return;
    conversation.scrollTo({ top: conversation.scrollHeight, behavior });
    isNearBottomRef.current = true;
    setShowJumpToLatest(false);
  }

  function onConversationScroll() {
    const conversation = conversationRef.current;
    if (!conversation) return;
    isNearBottomRef.current =
      conversation.scrollHeight - conversation.scrollTop - conversation.clientHeight < 120;
    if (isNearBottomRef.current) setShowJumpToLatest(false);
  }

  useEffect(() => {
    const newMessagesArrived = messages.length > previousMessageCountRef.current;
    previousMessageCountRef.current = messages.length;
    const intent = scrollIntentRef.current;
    scrollIntentRef.current = "";
    if (intent === "force" || isNearBottomRef.current) {
      scrollToLatest(intent === "force" ? "smooth" : "auto");
    } else if (newMessagesArrived) {
      setShowJumpToLatest(true);
    }
  }, [messages]);

  const refreshCart = useCallback(async () => {
    const requestId = ++cartFetchSequenceRef.current;
    setCartLoading(true);
    setCartError("");
    try {
      const result = await commerceApi.cart(token);
      if (requestId === cartFetchSequenceRef.current) setCart(result);
    } catch (requestError) {
      if (requestId !== cartFetchSequenceRef.current) return;
      if (requestError.status === 404) {
        setCart(null);
      } else {
        setCartError(getErrorMessage(requestError));
        setCart(null);
      }
    } finally {
      if (requestId === cartFetchSequenceRef.current) setCartLoading(false);
    }
  }, [token]);

  useEffect(() => { refreshCart(); }, [refreshCart]);

  async function sendMessage(text = draft, action = "message") {
    const message = text.trim();
    if (!message || requestLockRef.current || cartMutationLockRef.current) return;
    requestLockRef.current = true;
    scrollIntentRef.current = "force";
    setShowJumpToLatest(false);
    setDraft("");
    setBusy(true);
    setLoadingLabel("Genie is thinking");
    const userMessage = { id: makeSessionId(), role: "user", content: message };
    setMessages((current) => [...current, userMessage]);
    const requestId = makeSessionId();
    try {
      const response = await commerceApi.chat(token, sessionId, message, action);
      const resultData = response.data || null;
      if (response.confirmation_required) setConfirmAgain(true);
      setMessages((current) => [...current, {
        id: makeSessionId(),
        role: "assistant",
        content: response.reply,
        data: resultData?.success === false ? null : resultData,
      }]);

      const actualEvents = Array.isArray(response.tool_events) ? response.tool_events : [];
      if (actualEvents.length) {
        setToolEvents((current) => {
          const next = [...current];
          actualEvents.forEach((event, index) => {
            const mapped = {
              ...event,
              id: event.action_id || `${requestId}-${index}`,
            };
            const existingIndex = event.action_id
              ? next.findIndex((currentEvent) => currentEvent.action_id === event.action_id)
              : next.findIndex((currentEvent) => currentEvent.id === mapped.id);
            if (existingIndex >= 0) next[existingIndex] = { ...next[existingIndex], ...mapped };
            else next.unshift(mapped);
          });
          return next.slice(0, 40);
        });
      }

      if (resultData?.preview?.confirmation_id) {
        setPreview(resultData.preview);
        setConfirmAgain(false);
      }
      const completedTools = actualEvents
        .filter((event) => event.status === "completed")
        .map((event) => event.name);
      if (completedTools.includes("add_to_cart")) {
        if (preview) invalidatePreviewMessages("Your cart changed, so the previous order preview is no longer valid.");
        setPreview(null);
        setConfirmAgain(false);
      }
      if (completedTools.includes("place_order") && resultData?.order) {
        setPreview(null);
        setConfirmAgain(false);
        if (resultData.success) {
          invalidatePreviewMessages("This preview was used to place the order.");
        }
      } else if (actualEvents.some((event) => event.name === "place_order" && event.status === "failed")) {
        invalidatePreviewMessages("The backend rejected this confirmation. Please create and confirm a fresh order preview.");
        setPreview(null);
        setConfirmAgain(false);
      }
      const cartTools = new Set(["add_to_cart", "view_cart", "place_order", "cancel_order"]);
      if (actualEvents.some((event) =>
        cartTools.has(event.name) && !["blocked", "waiting_approval"].includes(event.status)
      )) {
        await refreshCart();
      }
    } catch (requestError) {
      const messageText = getErrorMessage(requestError);
      setMessages((current) => [...current, { id: makeSessionId(), role: "assistant", content: `I couldn’t complete that request. ${messageText}`, failed: true }]);
      if (requestError.status === 401) onLogout();
    } finally {
      setBusy(false);
      setLoadingLabel("");
      requestLockRef.current = false;
      inputRef.current?.focus();
    }
  }

  async function addFromMenu(dishId) {
    if (requestLockRef.current || cartMutationLockRef.current) return;
    await sendMessage(`Add ${dishId}`);
  }

  async function updateQuantity(item, quantity) {
    if (quantity < 1 || busy || requestLockRef.current || cartMutationLockRef.current) return;
    cartMutationLockRef.current = true;
    setBusyItem(item.id);
    setCartError("");
    if (preview) invalidatePreviewMessages("Your cart changed, so the previous order preview is no longer valid.");
    setPreview(null);
    setConfirmAgain(false);
    try {
      await commerceApi.updateCartItem(token, item.id, quantity);
      await refreshCart();
      setNotice("Cart updated. Please create a new order preview.");
      window.setTimeout(() => setNotice(""), 3200);
    } catch (requestError) {
      setCartError(getErrorMessage(requestError));
    } finally {
      setBusyItem("");
      cartMutationLockRef.current = false;
    }
  }

  async function removeItem(itemId) {
    if (busy || requestLockRef.current || cartMutationLockRef.current) return;
    cartMutationLockRef.current = true;
    setBusyItem(itemId);
    setCartError("");
    if (preview) invalidatePreviewMessages("Your cart changed, so the previous order preview is no longer valid.");
    setPreview(null);
    setConfirmAgain(false);
    try {
      await commerceApi.removeCartItem(token, itemId);
      await refreshCart();
      setNotice("Item removed. Please create a new order preview.");
      window.setTimeout(() => setNotice(""), 3200);
    } catch (requestError) {
      setCartError(getErrorMessage(requestError));
    } finally {
      setBusyItem("");
      cartMutationLockRef.current = false;
    }
  }

  async function createPreview() {
    if (busy || cartMutationLockRef.current) return;
    if (preview) invalidatePreviewMessages("A new order preview was requested. Review the latest preview.");
    setPreview(null);
    setConfirmAgain(false);
    setMobilePanel("chat");
    await sendMessage("Preview my order");
  }

  async function confirmOrder() {
    if (!preview || busy || cartMutationLockRef.current) return;
    setConfirming(true);
    try {
      const action = preview.requires_additional_confirmation && confirmAgain
        ? "confirm_high_value"
        : "confirm_order";
      await sendMessage(
        action === "confirm_high_value" ? "I explicitly confirm this high-value order." : "I explicitly confirm this order.",
        action,
      );
    } finally {
      setConfirming(false);
    }
  }

  async function showMenu(restaurantId) {
    if (requestLockRef.current || cartMutationLockRef.current) return;
    setMobilePanel("chat");
    setSearchOpen(false);
    await sendMessage(`Show menu ${restaurantId}`);
  }

  async function searchRestaurants(event) {
    event.preventDefault();
    setSearching(true);
    setSearchError("");
    try {
      const params = new URLSearchParams({ limit: "20" });
      if (searchForm.city.trim()) params.set("city", searchForm.city.trim());
      if (searchForm.cuisine.trim()) params.set("cuisine", searchForm.cuisine.trim());
      if (searchForm.min_rating) params.set("min_rating", searchForm.min_rating);
      if (searchForm.is_open !== "") params.set("is_open", searchForm.is_open);
      if (searchForm.vegetarian !== "") params.set("vegetarian", searchForm.vegetarian);
      if (searchForm.max_price_band) params.set("max_price_band", searchForm.max_price_band);
      const results = await apiRequest(`/restaurants?${params.toString()}`);
      setSearchResults(results);
    } catch (requestError) {
      setSearchError(getErrorMessage(requestError));
    } finally {
      setSearching(false);
    }
  }

  async function saveProfile(updates) {
    const saved = await authApi.updateProfile(token, updates);
    onProfile(saved);
  }

  function startNewChat() {
    scrollIntentRef.current = "force";
    setSessionId(makeSessionId());
    setMessages([INITIAL_MESSAGE]);
    setToolEvents([]);
    setPreview(null);
    setConfirmAgain(false);
    setSearchResults(null);
    setMobilePanel("chat");
  }

  const initial = useMemo(() => (profile.email || "?").charAt(0).toUpperCase(), [profile.email]);
  const actionBusy = busy || Boolean(busyItem);

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <div className="sidebar-brand"><span className="brand-mark"><Leaf size={20} /></span><span>Twiggy</span><span className="brand-pill">GENIE</span></div>
        <button className="new-chat-button" onClick={startNewChat} disabled={busy}><MessageSquarePlus size={17} /> New conversation</button>
        <div className="sidebar-label">WORKSPACE</div>
        <div className="conversation-current"><span className="conversation-dot" /><span>Current conversation</span></div>
        <div className="sidebar-spacer" />
        <div className="sidebar-trust"><ShieldCheck size={16} /><span>Your preferences are applied to every menu and cart action.</span></div>
        <button className="profile-button" onClick={() => setShowProfile(true)}>
          <span className="avatar">{initial}</span>
          <span className="profile-identity"><strong>{profile.email}</strong><small>{profile.city} · {profile.diet}</small></span>
          <Settings2 size={17} />
        </button>
        <button className="logout-button" onClick={onLogout}><LogOut size={16} /> Sign out</button>
      </aside>

      <main className={`chat-column ${mobilePanel === "chat" ? "mobile-active" : ""}`}>
        <header className="topbar">
          <button className="mobile-back" onClick={() => setMobilePanel("cart")} aria-label="Open order desk"><ArrowLeft size={17} /></button>
          <div className="genie-status"><span className="genie-avatar"><Sparkles size={17} /></span><div><strong>Genie</strong><span><i /> Ready to help</span></div></div>
          <div className="topbar-actions">
            <button className="search-trigger" onClick={() => setSearchOpen(true)}><Search size={16} /><span>Find a restaurant</span></button>
            <button className="mobile-cart-trigger" onClick={() => setMobilePanel("cart")}><ShoppingBag size={17} />{cart?.total_items ? <b>{cart.total_items}</b> : null}</button>
            <button className="top-profile" onClick={() => setShowProfile(true)} title="Food preferences"><span className="avatar small">{initial}</span><ChevronDown size={15} /></button>
            <button className="mobile-logout" onClick={onLogout} aria-label="Sign out" title="Sign out"><LogOut size={16} /></button>
          </div>
        </header>

        <div
          className="conversation"
          ref={conversationRef}
          onScroll={onConversationScroll}
          role="log"
          aria-live="polite"
          aria-relevant="additions text"
        >
          {messages.map((message) => (
            <article className={`message-row ${message.role}`} key={message.id}>
              {message.role === "assistant" && <span className="message-avatar"><Sparkles size={15} /></span>}
              <div className="message-content">
                {message.role === "assistant" && <div className="message-author">Genie <span>· Twiggy assistant</span></div>}
                <MessageText message={message} />
                {message.suggestions && <div className="suggestion-list">{message.suggestions.map((suggestion) => <button key={suggestion} onClick={() => sendMessage(suggestion)} disabled={actionBusy}>{suggestion}<ArrowUpRight size={13} /></button>)}</div>}
                {message.data && <MessageData data={message.data} onShowMenu={showMenu} onAdd={addFromMenu} onConfirm={confirmOrder} confirming={confirming || actionBusy} confirmAgain={confirmAgain} busy={actionBusy} />}
              </div>
            </article>
          ))}
          {busy && <div className="message-row assistant"><span className="message-avatar"><Sparkles size={15} /></span><div className="typing-state"><LoaderCircle className="spin" size={16} /><span>{loadingLabel || "Genie is working"}</span></div></div>}
        </div>
        {showJumpToLatest && (
          <button className="jump-to-latest" onClick={() => scrollToLatest("smooth")}>
            <ArrowDown size={15} /> Jump to latest
          </button>
        )}

        <div className="composer-wrap">
          {notice && <div className="notice-banner"><Check size={15} />{notice}<button onClick={() => setNotice("")}><X size={14} /></button></div>}
          {preview && !messages.some((message) => message.data?.preview?.confirmation_id === preview.confirmation_id) && (
            <OrderPreviewCard preview={preview} onConfirm={confirmOrder} confirming={confirming} confirmAgain={confirmAgain} />
          )}
          <form className="composer" onSubmit={(event) => { event.preventDefault(); sendMessage(); }}>
            <textarea ref={inputRef} rows="1" value={draft} disabled={actionBusy} onChange={(event) => setDraft(event.target.value)} onKeyDown={(event) => { if (event.key === "Enter" && !event.shiftKey) { event.preventDefault(); sendMessage(); } }} placeholder="Tell Genie what you’re in the mood for…" aria-label="Message Genie" />
            <div className="composer-bottom"><span><ShieldCheck size={13} /> Dietary and allergen checks are enforced by Twiggy</span><button className="send-button" type="submit" disabled={!draft.trim() || actionBusy} aria-label="Send message"><Send size={17} /></button></div>
          </form>
          <p className="composer-disclaimer">Genie works with the restaurant data available in Twiggy. Always verify allergy information with the restaurant.</p>
        </div>
      </main>

      <aside className={`right-panel ${mobilePanel === "cart" ? "mobile-active" : ""}`}>
        <div className="right-panel-header"><div><span className="eyebrow">YOUR SESSION</span><h1>Order desk</h1></div><button className="mobile-back mobile-back-light" onClick={() => setMobilePanel("chat")}><ArrowLeft size={17} /></button></div>
        <div className="right-panel-content">
          <CartPanel cart={cart} loading={cartLoading} error={cartError} onRefresh={() => refreshCart()} onQuantity={updateQuantity} onRemove={removeItem} onPreview={createPreview} busyItem={busyItem} busy={actionBusy} />
          <div className="panel-divider" />
          <ToolActivity events={toolEvents} />
          <div className="preferences-card"><div className="preferences-heading"><span className="section-icon green"><Leaf size={15} /></span><strong>Your food profile</strong><button className="text-button" onClick={() => setShowProfile(true)}>Edit</button></div><div className="preference-chips"><span>{profile.diet}</span><span>{profile.city}</span><span>Budget {money(profile.budget)}</span></div><p>Allergens: {(profile.allergens || []).length ? profile.allergens.join(", ") : "None listed"}</p></div>
        </div>
        <footer className="right-panel-footer"><ShieldCheck size={14} /> Your cart and orders are private to your account.</footer>
      </aside>

      {showProfile && <ProfileEditor profile={profile} onClose={() => setShowProfile(false)} onSave={saveProfile} />}
      {searchOpen && (
        <div className="modal-backdrop" onMouseDown={(event) => event.target === event.currentTarget && setSearchOpen(false)}>
          <section className="modal-card search-modal" role="dialog" aria-modal="true" aria-labelledby="search-title">
            <div className="modal-heading"><div><p className="eyebrow">DISCOVER</p><h2 id="search-title">Find a restaurant</h2></div><button className="icon-button" onClick={() => setSearchOpen(false)} aria-label="Close"><X size={19} /></button></div>
            <form className="search-form" onSubmit={searchRestaurants}>
              <label>City<input value={searchForm.city} onChange={(e) => setSearchForm({ ...searchForm, city: e.target.value })} placeholder="Bengaluru" /></label>
              <label>Cuisine<input value={searchForm.cuisine} onChange={(e) => setSearchForm({ ...searchForm, cuisine: e.target.value })} placeholder="South Indian" /></label>
              <div className="form-row">
                <label>Minimum rating<select value={searchForm.min_rating} onChange={(e) => setSearchForm({ ...searchForm, min_rating: e.target.value })}><option value="">Any rating</option><option value="3">3.0+</option><option value="4">4.0+</option><option value="4.5">4.5+</option></select></label>
                <label>Availability<select value={searchForm.is_open} onChange={(e) => setSearchForm({ ...searchForm, is_open: e.target.value })}><option value="true">Open now</option><option value="">Any</option><option value="false">Closed</option></select></label>
              </div>
              <div className="form-row">
                <label>Vegetarian options<select value={searchForm.vegetarian} onChange={(e) => setSearchForm({ ...searchForm, vegetarian: e.target.value })}><option value="">Any menu</option><option value="true">Has vegetarian dishes</option></select></label>
                <label>Maximum price band<select value={searchForm.max_price_band} onChange={(e) => setSearchForm({ ...searchForm, max_price_band: e.target.value })}><option value="">Any price</option><option value="1">₹</option><option value="2">₹₹ or less</option><option value="3">₹₹₹ or less</option><option value="4">Any band</option></select></label>
              </div>
              {searchError && <div className="inline-error">{searchError}</div>}
              <button className="primary-button" disabled={searching}>{searching ? "Searching…" : <><Search size={16} /> Search restaurants</>}</button>
            </form>
            {searchResults && <div className="search-results"><div className="search-results-title">{searchResults.length} restaurant{searchResults.length === 1 ? "" : "s"} found</div>{searchResults.length ? <RestaurantList restaurants={searchResults} onShowMenu={showMenu} /> : <p className="muted">Try another city or cuisine.</p>}</div>}
          </section>
        </div>
      )}
    </div>
  );
}

export default function App() {
  const [token, setToken] = useState(() => sessionStorage.getItem(TOKEN_KEY) || "");
  const [profile, setProfile] = useState(null);
  const [loadingProfile, setLoadingProfile] = useState(Boolean(sessionStorage.getItem(TOKEN_KEY)));
  const [authError, setAuthError] = useState("");

  const logout = useCallback(() => {
    sessionStorage.removeItem(TOKEN_KEY);
    sessionStorage.removeItem(SESSION_KEY);
    setToken("");
    setProfile(null);
    setLoadingProfile(false);
  }, []);

  useEffect(() => {
    if (!token) {
      setLoadingProfile(false);
      return;
    }
    let active = true;
    setLoadingProfile(true);
    authApi.profile(token)
      .then((result) => { if (active) setProfile(result); })
      .catch((error) => {
        if (!active) return;
        if (error.status === 401) logout();
        else setAuthError(getErrorMessage(error));
      })
      .finally(() => { if (active) setLoadingProfile(false); });
    return () => { active = false; };
  }, [token, logout]);

  function authenticate(accessToken) {
    sessionStorage.setItem(TOKEN_KEY, accessToken);
    setAuthError("");
    setToken(accessToken);
  }

  if (loadingProfile) {
    return <div className="app-loading"><span className="brand-mark"><Leaf size={20} /></span><LoaderCircle className="spin" size={19} /> Loading your Twiggy profile…</div>;
  }
  if (!token || !profile) {
    return <><AuthScreen onAuthenticated={authenticate} />{authError && <div className="auth-floating-error" role="alert">{authError}<button onClick={() => setAuthError("")}><X size={14} /></button></div>}</>;
  }
  return <Dashboard token={token} profile={profile} onProfile={setProfile} onLogout={logout} />;
}
