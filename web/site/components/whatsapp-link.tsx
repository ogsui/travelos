import { whatsappHref } from "@/lib/site";

type WhatsAppLinkProps = {
  message: string;
  label?: string;
};

/**
 * A click-to-chat deep link. The visitor initiates the message in their own app;
 * the system never sends anything. Without an owner-approved number the link is
 * replaced by a configuration note instead of inventing one.
 */
export function WhatsAppLink({ message, label = "Chat on WhatsApp" }: WhatsAppLinkProps) {
  const href = whatsappHref(message);

  if (href === null) {
    return (
      <p className="config-note">
        WhatsApp chat is not configured yet. An owner-approved number is required to enable it.
      </p>
    );
  }

  return (
    <a className="button" href={href} rel="noopener noreferrer" target="_blank">
      {label}
    </a>
  );
}
