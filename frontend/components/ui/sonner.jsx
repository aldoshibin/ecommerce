"use client";

import { Toaster as Sonner } from "sonner";

export function Toaster(props) {
  return (
    <Sonner
      // Top-centre: clear of the page-header actions and the sticky right-hand columns (toasts pause and expand on hover,
      // so in the top-right corner they could sit on top of a primary button such as "Create product").
      position="top-center"
      richColors
      closeButton
      toastOptions={{ classNames: { toast: "font-sans" } }}
      {...props}
    />
  );
}
