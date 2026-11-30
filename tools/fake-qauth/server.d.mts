export interface FakeQauth {
    /** listens on a free port (or the one given) and resolves to the base URL */
    listen(port?: number): Promise<string>;
    close(): Promise<void>;
}
export function createFakeQauth(): FakeQauth;
