import "@knowledge-agent/ui/styles.css";
export const metadata = { title: "Knowledge Agent", description: "企业知识问答工作台" };
export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return <html lang="zh-CN"><body>{children}</body></html>;
}
