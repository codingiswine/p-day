// 한 IP에서 수십 번 가입·로그인하는 통합 테스트가 IP 제한에 걸리지 않게 한다.
process.env.AUTH_PER_MIN ??= '100000';
