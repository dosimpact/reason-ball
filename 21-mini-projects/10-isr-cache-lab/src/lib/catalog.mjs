export const parts = ['summary', 'stock', 'reviews', 'shipping', 'recommendations']

const hot = [
  ['coffee', '하우스 블렌드 커피', 12000],
  ['cold-brew', '콜드브루 원액', 16500],
  ['decaf', '디카페인 블렌드', 15500],
  ['espresso', '에스프레소 블렌드', 18000],
  ['drip-bag', '드립백 세트', 12500],
].map(([sku, name, price]) => ({ sku, name, price, tier: 'hot' }))

const series = [
  { tier: 'regular', prefix: 'single-origin', name: '싱글 오리진', size: 15, price: 14000, step: 500 },
  { tier: 'tail', prefix: 'seasonal', name: '시즌 한정 블렌드', size: 40, price: 10000, step: 300 },
]

export const catalog = [...hot, ...series.flatMap(({ tier, prefix, name, size, price, step }) =>
  Array.from({ length: size }, (_, index) => {
    const number = String(index + 1).padStart(2, '0')
    return { tier, sku: `${prefix}-${number}`, name: `${name} ${number}`, price: price + index * step }
  }),
)].map((product, index) => ({
  ...product,
  description: '원두의 산지와 로스팅 특성을 비교할 수 있는 실습용 상품입니다.',
  stock: 8 + (index * 11) % 95,
  rating: (4.1 + (index % 9) / 10).toFixed(1),
  reviewCount: 4 + (index * 29) % 380,
  shippingDays: 1 + index % 3,
  delayMs: [14, 24, 36, 19, 45].map((delay) => delay + (index * 7) % 29),
}))

export const productsBySku = new Map(catalog.map((product) => [product.sku, product]))
