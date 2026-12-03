import './styles.css'

export const metadata = {
  title: 'ISR 캐시 실험실',
  description: '두 Next.js 인스턴스의 상품 페이지 캐시 비교',
}

export default function RootLayout({ children }) {
  return <html lang="ko"><body>{children}</body></html>
}
