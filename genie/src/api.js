const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL || "http://127.0.0.1:8000").replace(/\/$/, "");

export class ApiError extends Error {
  constructor(message, status) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

export async function apiRequest(path, { token, ...options } = {}) {
  const headers = new Headers(options.headers || {});
  if (options.body && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  if (token) headers.set("Authorization", `Bearer ${token}`);

  let response;
  try {
    response = await fetch(`${API_BASE_URL}${path}`, { ...options, headers });
  } catch {
    throw new ApiError("Could not reach Twiggy. Check that the API is running and try again.", 0);
  }

  const contentType = response.headers.get("content-type") || "";
  const payload = contentType.includes("application/json")
    ? await response.json()
    : await response.text();

  if (!response.ok) {
    const detail = typeof payload === "object" ? payload?.detail : payload;
    throw new ApiError(detail || `Request failed (${response.status}).`, response.status);
  }
  return payload;
}

export const authApi = {
  login: (email, password) =>
    apiRequest("/auth/login", { method: "POST", body: JSON.stringify({ email, password }) }),
  signup: (profile) =>
    apiRequest("/auth/signup", { method: "POST", body: JSON.stringify(profile) }),
  profile: (token) => apiRequest("/auth/me", { token }),
  updateProfile: (token, profile) =>
    apiRequest("/auth/me", { token, method: "PATCH", body: JSON.stringify(profile) }),
};

export const commerceApi = {
  cart: (token) => apiRequest("/cart", { token }),
  updateCartItem: (token, itemId, quantity) =>
    apiRequest(`/cart/items/${encodeURIComponent(itemId)}`, {
      token,
      method: "PATCH",
      body: JSON.stringify({ quantity }),
    }),
  removeCartItem: (token, itemId) =>
    apiRequest(`/cart/items/${encodeURIComponent(itemId)}`, { token, method: "DELETE" }),
  addDish: (token, dishId, quantity = 1) =>
    apiRequest("/cart/add", {
      token,
      method: "POST",
      body: JSON.stringify({ dish_id: dishId, quantity }),
    }),
  previewOrder: (token) => apiRequest("/orders/preview", { token, method: "POST" }),
  placeOrder: (token, confirmationId, highValueConfirmed = false) =>
    apiRequest("/orders/place", {
      token,
      method: "POST",
      body: JSON.stringify({
        confirmation_id: confirmationId,
        user_confirmed: true,
        high_value_confirmed: highValueConfirmed,
      }),
    }),
  trackOrder: (token, orderId) =>
    apiRequest(`/orders/${encodeURIComponent(orderId)}/track`, { token }),
  cancelOrder: (token, orderId) =>
    apiRequest(`/orders/${encodeURIComponent(orderId)}/cancel`, { token, method: "POST" }),
  chat: (token, sessionId, message, action = "message") =>
    apiRequest("/genie/chat", {
      token,
      method: "POST",
      body: JSON.stringify({ session_id: sessionId, message, action }),
    }),
};
