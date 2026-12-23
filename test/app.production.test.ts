import request from 'supertest';

describe('배포 환경(NODE_ENV=production)', () => {
  const env = { ...process.env };
  afterEach(() => {
    process.env = { ...env };
    jest.resetModules();
  });

  it('약한 SESSION_SECRET이면 서버가 뜨지 않는다', () => {
    process.env.NODE_ENV = 'production';
    process.env.SESSION_SECRET = 'change-this-secret-in-production';
    expect(() => jest.isolateModules(() => require('../src/app'))).toThrow('SESSION_SECRET');
  });

  it('모의 본인확인으로 비밀번호를 바꾸는 흐름은 닫혀 있다', async () => {
    process.env.NODE_ENV = 'production';
    process.env.SESSION_SECRET = 'x'.repeat(40);
    let app: import('express').Express;
    jest.isolateModules(() => ({ app } = require('../src/app')));
    const r = await request(app!).post('/find-password/verify').type('form').send({ username: 'someone', phone: '010-1234-5678' });
    expect(r.status).toBe(404);
    expect((await request(app!).get('/find-id')).status).toBe(404);
    expect(r.headers['x-powered-by']).toBeUndefined();
  });
});
