export interface Alerta {
  id: number;
  id_usuario: string;
  evento: string;
  ip: string;
  jsonb: Record<string, unknown>;
  hash_anterior: string;
  hash_atual: string;
  assinatura: string; // base64
  criado_em: string;
}

// Hash e assinatura são calculados pelo servidor; o cliente só envia o conteúdo do alerta
export interface AlertaCriar {
  id_usuario?: string | null;
  evento: string;
  ip: string;
  jsonb: Record<string, unknown>;
}

export interface VerificacaoAlertas {
  integros: boolean;
  total: number;
  invalidos: number[];
  // Alertas criados até a v1.0 com hash do cliente: não verificáveis, listados à parte
  legados: number[];
}
