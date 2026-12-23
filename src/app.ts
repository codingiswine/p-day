import 'dotenv/config';
import express from 'express';
import session from 'express-session';
import path from 'path';
import { authRouter } from './routes/auth';
import { moviesRouter } from './routes/movies';
import { bookingsRouter } from './routes/bookings';
import { agentRouter } from './routes/agent';
import { todayRouter } from './routes/today';
import { perIp } from './middleware/rateLimit';

export const app = express();

// 배포 환경에서 예시 값이나 빈 값으로 세션을 서명하면 누구나 세션 쿠키를 위조할 수 있다.
const secret = process.env.SESSION_SECRET;
if (process.env.NODE_ENV === 'production' && (!secret || secret.length < 32 || secret.startsWith('change-'))) {
  throw new Error('SESSION_SECRET을 32자 이상 무작위 값으로 설정하세요.');
}
// 프록시(로드밸런서) 뒤에서는 이 값을 켜야 req.ip가 실제 사용자 IP가 된다. 안 켜면 모든 사용자가 한 IP로 묶여 제한에 같이 걸린다.
if (process.env.TRUST_PROXY) app.set('trust proxy', Number(process.env.TRUST_PROXY) || process.env.TRUST_PROXY);
app.disable('x-powered-by');
app.use((_req, res, next) => {
  res.set({
    'X-Content-Type-Options': 'nosniff',
    'X-Frame-Options': 'DENY',
    'Referrer-Policy': 'strict-origin-when-cross-origin',
  });
  next();
});

app.set('view engine', 'ejs');
app.set('views', path.join(__dirname, 'views'));
app.use(express.urlencoded({ extended: true }));
app.use(express.json());
app.use(express.static(path.join(__dirname, 'public')));
app.use(
  session({
    secret: secret || 'dev-secret',
    resave: false,
    saveUninitialized: false,
    cookie: {
      // 세션 쿠키를 JS로 읽을 이유가 없다 — XSS로 탈취당하는 통로만 열어준다.
      httpOnly: true,
      // 예매·취소·결제는 전부 세션 쿠키만으로 인증되는 POST라, 다른 사이트가
      // 몰래 폼을 제출하면 그대로 실행될 수 있다(CSRF). sameSite: 'lax'면
      // 브라우저가 교차 사이트 POST에 쿠키를 붙이지 않아 이 경로가 막힌다.
      // 최신 브라우저의 기본값이기도 하지만 기본값에 기대지 않고 명시한다.
      sameSite: 'lax',
      secure: process.env.NODE_ENV === 'production',
    },
  })
);

app.use((req, res, next) => {
  res.locals.userId = req.session.userId;
  next();
});

// 첫 화면은 P의 하루. 이전 버전(가상 극장 예매)은 /movies부터 그대로 둔다.
app.use(todayRouter());
app.get('/support', (_req, res) => res.render('support'));
// 아이디·비밀번호 찾기는 실제 본인인증 없이 휴대폰 번호만 맞으면 통과하는 모의 흐름이라,
// 배포 환경에서 열어 두면 아이디와 번호를 아는 사람 누구나 비밀번호를 바꿀 수 있다(계정 탈취).
// ponytail: 배포에서는 닫아 둔다. 본인인증(SMS·이메일 링크)이나 소셜 로그인을 붙이면 다시 연다.
if (process.env.NODE_ENV === 'production') {
  app.use(['/find-id', '/find-password'], (_req, res) => {
    res.status(404).render('error', { status: 404, message: '페이지를 찾을 수 없습니다.' });
  });
}
// 로그인·가입·계정 찾기: 대입 공격과 계정 대량 생성을 IP 단위로 늦춘다.
app.post(['/login', '/signup', '/find-id/verify', '/find-password/verify', '/find-password/reset'], perIp(Number(process.env.AUTH_PER_MIN) || 10));
app.use(authRouter);
app.use(moviesRouter);
app.use(bookingsRouter);
app.use(agentRouter);

// 어느 라우트에도 걸리지 않은 주소. 두면 Express 기본 404("Cannot GET /...")가
// 영문 맨 텍스트로 나가서, 사이트를 벗어난 것처럼 보인다.
app.use((_req, res) => {
  res.status(404).render('error', { status: 404, message: '페이지를 찾을 수 없습니다.' });
});

app.use((err: Error, _req: express.Request, res: express.Response, _next: express.NextFunction) => {
  console.error(err);
  // 실패한 화면에서도 헤더/푸터가 그대로 있어야 사용자가 다음 행동을 할 수 있다.
  // 원인 메시지는 로그로만 남기고 화면에는 노출하지 않는다.
  res.status(500).render('error', { status: 500, message: '서버 오류가 발생했습니다.' });
});

if (require.main === module) {
  const port = process.env.PORT || 3000;
  app.listen(port, () => console.log(`listening on http://localhost:${port}`));
}
