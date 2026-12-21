# Datastore Server
Datastore Server is a sample application used to simulate an in-memory key/value datastore server that supports transactions. The Datastore server should be able to support multiple clients.

## Design Choices and Assumptions
1. Datastore needs a way to associate a transaction ID for each transaction. 
   Since 
     - the requirement is it does not require a protocol change
     - the transaction is initiated by a TCP socket connection, the client IP address and client port  number are used to form transaction id, where the constraint is the same TP socket connection cannot be used for multiple concurrent transactions by the same or different threads on the client side. This constraint means only one active transaction is allowed per TCP connection.  If that happens, the datastore will return an error status on the subsequent START.
   
2. Constraint: Only one thread is allowed per TCP connection. And with the constraint #1, only one active transaction per thread per TCP connection is allowed. With this constraint, only put, commit, and rollback need explicit lock. This lock is needed for all_keys_active_transactions in DatastoreService, because it is used to track the concurrent transactions that put the same key. This use of lock is needed to 
      - handle duplicate keys across multiple transactions in different threads 
      - prevent race condition where one transaction is updating all_keys_active_transactions 
        to add itself for its shared key, while another transaction is also doing the same
        thing for the same shared key all_keys_active_transactions.  
   
3. start_transaction does not need explicit lock, because of  
      - constraint #1 where there is only one thread per connection.
      - design choice to use client_address as the transaction id, which is unique across multiple
        TCP connections and thereby unique across multiple threads.
      so if the same client issues multiple START on the same connection, the datastore
      will return an error for subsequent START.
   
4. cleanup_transaction is used when the connection is closed or dropped.
   
5. Method get_transaction_id in DatastoreService is used to encapsulate the logic of getting the transaction Id which would then be used by other methods in DatastoreService. This way it can evolve without causing ripple effect. 
   
6. Allow only one active transaction for each TCP connection. If the current transaction is not committed yet, and if the client issues another START on the same socket connection, it would return an error to the client.
   
7. Multiple concurrent transactions need to be done by multiple concurrent TCP connections. This is done and tested in datastore_client_test.py where it uses multiple threads to do that. 
   
8. main.py is the entry point of the datastore server. In addition to its code, it also has code to test multiple concurrent transactions directly without using clients going through TCP connection. These local test code is used for validation during development. The other tests are in datastore_client_test.
   
9. datastore_client_test.py is the entry point of the client test app. It is used to run various tests. 
   
10. The code is structured based on Separation of Concerns principle as followed:
   - main.py handles external interface to the client app. 
   - DatastoreService.py provides 
     - the functional operations for datastore service 
     - coordination of multiple transactions
     - invoking the operations of the corresponding transaction
   - DatastoreTransaction.py provides the operations for itself. 

    The general approach for the code directory structure is datastore is the top-level module.
     Under the top-level directory are other modules for common components such as
    - dao
    - entity
    - service
    - util
    - other modules as applicable
      
11. DatastoreTransaction.py is placed under entity directory for illustration purposes to  indicate it is not to be used by itself as a service.
    
12. DatastoreService consists of
    - datastore is the main datastore. It is a dict type
    - datastore_transaction_map is a dict. It is used to keep track of the on-going transactions. 
          Committed and rolled back transactions are removed from datastore_transaction_map.
    - shared_transaction_datadstore is a dict. It is used to track the on-going transactions with duplicate keys. 
        - Its key is the same key in Put. 
        - Its value is a Set of on-going transactions that Put the same key. The first transaction that commits would flag the other transaction 
        in this Set, so that when they commit, they would fail.
        - curr_transaction_count is not required. It is used to demonstrate the technique to collect metrics.
        - lock is used for mutual exclusive operation

