export function UserMessage({ text }: { text: string }) {
  if (!text) return null;
  return (
    <article className="message user-message">
      <div className="message-label">User</div>
      <p>{text}</p>
    </article>
  );
}
